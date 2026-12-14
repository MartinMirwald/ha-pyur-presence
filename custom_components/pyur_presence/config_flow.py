"""Configure the local cable box and select which devices to track."""

from ipaddress import IPv4Address

import probatio

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import (
    CONF_DEVICES,
    CONF_POLL_INTERVALS,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
    PresenceEntry,
)
from .api import Host, InvalidAuth, Router, RouterError

PASSWORD = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))
POLL_INTERVAL = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=MIN_POLL_INTERVAL,
        max=MAX_POLL_INTERVAL,
        step=1,
        mode=selector.NumberSelectorMode.BOX,
        unit_of_measurement="s",
    )
)


def _read_once(address: str, password: str) -> dict[str, Host]:
    router = Router(address, password)
    try:
        return router.get_hosts()
    finally:
        router.close()


def _labels(hosts: dict[str, Host], saved: dict[str, str]) -> dict[str, str]:
    return saved | {mac: host.name for mac, host in hosts.items()}


def _device_label(mac: str, name: str, hosts: dict[str, Host]) -> str:
    host = hosts.get(mac)
    address = host.ip if host and host.ip else mac
    return f"{name} · {address}"


def _device_schema(
    hosts: dict[str, Host], names: dict[str, str], selected: list[str]
) -> probatio.Schema:
    options = [
        {"value": mac, "label": _device_label(mac, name, hosts)}
        for mac, name in sorted(names.items(), key=lambda item: (item[1].casefold(), item[0]))
    ]
    return probatio.Schema(
        {
            probatio.Required(CONF_DEVICES, default=selected): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options, multiple=True)
            )
        }
    )


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up credentials and devices using the Home Assistant UI."""

    def __init__(self) -> None:
        self.address = ""
        self.password = ""
        self.hosts: dict[str, Host] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: PresenceEntry) -> config_entries.OptionsFlow:
        return PresenceOptions()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                self.address = str(IPv4Address(user_input[CONF_HOST].strip()))
                await self.async_set_unique_id(self.address)
                self._abort_if_unique_id_configured()
                self.password = user_input[CONF_PASSWORD]
                self.hosts = await self.hass.async_add_executor_job(
                    _read_once, self.address, self.password
                )
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except RouterError:
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_devices()
        schema = probatio.Schema(
            {
                probatio.Required(CONF_HOST, default="192.168.0.1"): str,
                probatio.Required(CONF_PASSWORD): PASSWORD,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_devices(self, user_input=None):
        names = _labels(self.hosts, {})
        if user_input is not None:
            return self.async_create_entry(
                title=f"PŸUR Kabelbox ({self.address})",
                data={CONF_HOST: self.address, CONF_PASSWORD: self.password},
                options={CONF_DEVICES: {mac: names[mac] for mac in user_input[CONF_DEVICES]}},
            )
        return self.async_show_form(
            step_id="devices", data_schema=_device_schema(self.hosts, names, [])
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            try:
                await self.hass.async_add_executor_job(_read_once, entry.data[CONF_HOST], password)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except RouterError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_PASSWORD: password})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_PASSWORD): PASSWORD}),
            errors=errors,
        )


class PresenceOptions(config_entries.OptionsFlowWithReload):
    """Choose tracked devices and their individual refresh intervals."""

    def __init__(self) -> None:
        self.devices: dict[str, str] = {}

    async def async_step_init(self, user_input=None):
        entry: PresenceEntry = self.config_entry
        hosts = entry.runtime_data.data or {}
        saved = entry.options.get(CONF_DEVICES, {})
        names = _labels(hosts, saved)
        if user_input is not None:
            self.devices = {mac: names[mac] for mac in user_input[CONF_DEVICES]}
            if not self.devices:
                return self.async_create_entry(data={CONF_DEVICES: {}})
            return await self.async_step_intervals()
        return self.async_show_form(
            step_id="init", data_schema=_device_schema(hosts, names, list(saved))
        )

    async def async_step_intervals(self, user_input=None):
        entry: PresenceEntry = self.config_entry
        hosts = entry.runtime_data.data or {}
        saved = entry.options.get(CONF_POLL_INTERVALS, {})
        values = {mac: saved.get(mac, DEFAULT_POLL_INTERVAL) for mac in self.devices}
        errors = {}
        if user_input is not None:
            values = {mac: float(value) for mac, value in user_input[CONF_POLL_INTERVALS].items()}
            if all(value.is_integer() for value in values.values()):
                return self.async_create_entry(
                    data={
                        CONF_DEVICES: self.devices,
                        CONF_POLL_INTERVALS: {mac: int(value) for mac, value in values.items()},
                    }
                )
            errors[CONF_POLL_INTERVALS] = "invalid_poll_interval"
        fields = {
            mac: {
                "selector": POLL_INTERVAL,
                "label": _device_label(mac, name, hosts),
                "required": True,
            }
            for mac, name in self.devices.items()
        }
        schema = probatio.Schema(
            {
                probatio.Required(CONF_POLL_INTERVALS, default=values): selector.ObjectSelector(
                    selector.ObjectSelectorConfig(fields=fields)
                )
            }
        )
        return self.async_show_form(step_id="intervals", data_schema=schema, errors=errors)
