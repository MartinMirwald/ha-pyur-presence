"""Network and cable connection diagnostics for the PŸUR cable box."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
import logging
from typing import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS, EntityCategory, UnitOfFrequency, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import CONF_DEVICES, DOMAIN, PresenceEntry
from .api import Host, InvalidAuth, RouterError
from .diagnostics import Channel, Value, interval_errors, parse_device, parse_docsis, parse_stations

LOGGER = logging.getLogger(__name__)
POLL_INTERVAL = timedelta(minutes=2)
BANDS = {"wifi_24": "2.4 GHz", "wifi_5": "5 GHz"}


@dataclass(frozen=True)
class RouterMetrics:
    """One diagnostic snapshot with independent results for each endpoint."""

    summary: dict[str, Value]
    channels: dict[tuple[str, int], Channel] | None
    stations: dict[str, dict[str, str | None] | None]


class DiagnosticsCoordinator(DataUpdateCoordinator[RouterMetrics]):
    """Use the presence session for less frequent diagnostic queries."""

    def __init__(self, hass: HomeAssistant, entry: PresenceEntry) -> None:
        super().__init__(
            hass, LOGGER, name=f"{DOMAIN} diagnostics", config_entry=entry,
            update_interval=POLL_INTERVAL,
        )
        self.router = entry.runtime_data.router

    async def _read(self, path: str) -> object:
        try:
            return await self.hass.async_add_executor_job(self.router.read, path)
        except InvalidAuth:
            # The presence coordinator handles reauthentication.
            raise
        except RouterError as error:
            LOGGER.debug("Could not read router diagnostics at %s: %s", path, error)
            return None

    async def _async_update_data(self) -> RouterMetrics:
        try:
            device = parse_device(await self._read("device"))
            sampled_at = dt_util.utcnow()
            stations = {
                "wifi_24": parse_stations(await self._read("wireless/assoclist24")),
                "wifi_5": parse_stations(await self._read("wireless/assoclist5")),
            }
            channels = parse_docsis(await self._read("docsis-info/connection"))
        except InvalidAuth:
            return RouterMetrics({}, None, dict.fromkeys(BANDS))

        previous = self.data
        uptime = device.get("uptime")
        restarted = False
        if isinstance(uptime, int) and uptime <= sampled_at.timestamp():
            last_boot = (sampled_at - timedelta(seconds=uptime)).replace(microsecond=0)
            previous_boot = previous.summary.get("last_boot") if previous else None
            if isinstance(previous_boot, datetime):
                if abs(last_boot - previous_boot) <= timedelta(seconds=5):
                    last_boot = previous_boot
                else:
                    restarted = True
            device["last_boot"] = last_boot
        if previous and isinstance(boots := device.get("boot_count"), int):
            old_boots = previous.summary.get("boot_count")
            restarted = restarted or isinstance(old_boots, int) and old_boots != boots

        summary = device | {
            key: len(devices) if devices is not None else None
            for key, devices in stations.items()
        }
        summary["uncorrectable_interval"] = interval_errors(
            previous.channels if previous and not restarted else None, channels
        )
        if channels is not None:
            downstream = [channel.values for (side, _), channel in channels.items() if side == "downstream"]
            upstream = [channel.values for (side, _), channel in channels.items() if side == "upstream"]
            snrs = [
                channel["snr"] for channel in downstream
                if isinstance(channel["snr"], float) and "QAM" in str(channel["modulation"]).upper()
            ]
            ds_power = [channel["power"] for channel in downstream if isinstance(channel["power"], float)]
            us_power = [channel["power"] for channel in upstream if isinstance(channel["power"], float)]
            summary.update(
                downstream_count=len(downstream),
                upstream_count=len(upstream),
                downstream_min_snr=min(snrs, default=None),
                downstream_min_power=min(ds_power, default=None),
                downstream_max_power=max(ds_power, default=None),
                upstream_min_power=min(us_power, default=None),
                upstream_max_power=max(us_power, default=None),
            )
        return RouterMetrics(summary, channels, stations)


def _description(
    key: str, *, enabled: bool = False, unit: str | None = None,
    device_class: SensorDeviceClass | None = None, state_class: SensorStateClass | None = None,
) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, translation_key=key, entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=enabled, native_unit_of_measurement=unit,
        device_class=device_class, state_class=state_class,
    )


MEASUREMENT = SensorStateClass.MEASUREMENT
COUNT = SensorStateClass.TOTAL_INCREASING
TIMESTAMP = SensorDeviceClass.TIMESTAMP
SUMMARY = (
    _description("active_devices", enabled=True, state_class=MEASUREMENT),
    _description("known_devices", state_class=MEASUREMENT),
    _description("wifi_24", state_class=MEASUREMENT),
    _description("wifi_5", state_class=MEASUREMENT),
    _description("last_boot", enabled=True, device_class=TIMESTAMP),
    _description("uptime", unit=UnitOfTime.SECONDS, device_class=SensorDeviceClass.DURATION),
    _description("boot_count", state_class=COUNT),
    _description("firmware"),
    _description("hardware_version"),
    _description("model"),
    _description("downstream_count", state_class=MEASUREMENT),
    _description("upstream_count", state_class=MEASUREMENT),
    _description("downstream_min_snr", enabled=True, unit=SIGNAL_STRENGTH_DECIBELS, state_class=MEASUREMENT),
    _description("downstream_min_power", unit="dBmV", state_class=MEASUREMENT),
    _description("downstream_max_power", unit="dBmV", state_class=MEASUREMENT),
    _description("upstream_min_power", unit="dBmV", state_class=MEASUREMENT),
    _description("upstream_max_power", unit="dBmV", state_class=MEASUREMENT),
    _description("uncorrectable_interval", enabled=True, state_class=MEASUREMENT),
)
CLIENT_FIELDS = {
    "client_ip": "ip",
    "client_link": "link",
    "client_last_seen": "last_seen",
}
CLIENT_WIFI = ("client_wifi_band", "client_wifi_rate_24", "client_wifi_rate_5")
CHANNEL_DESCRIPTIONS = {
    "frequency": _description("frequency", unit=UnitOfFrequency.MEGAHERTZ, device_class=SensorDeviceClass.FREQUENCY),
    "power": _description("power", unit="dBmV", state_class=MEASUREMENT),
    "modulation": _description("modulation"),
    "snr": _description("snr", unit=SIGNAL_STRENGTH_DECIBELS, state_class=MEASUREMENT),
    "symbol_rate": _description("symbol_rate"),
    "unerrored_codewords": _description("unerrored_codewords", state_class=COUNT),
    "correctable_codewords": _description("correctable_codewords", state_class=COUNT),
    "uncorrectable_codewords": _description("uncorrectable_codewords", state_class=COUNT),
}


def _active_device_count(hosts: dict[str, Host]) -> int:
    return sum(host.active for host in hosts.values())


def _summary_value(metrics: RouterMetrics, key: str) -> Value:
    return metrics.summary.get(key)


def _host_value(hosts: dict[str, Host], mac: str, field: str) -> Value:
    host = hosts.get(mac)
    return getattr(host, field) if host else None


def _wifi_value(metrics: RouterMetrics, mac: str, key: str) -> Value:
    if key == "client_wifi_band":
        return " + ".join(
            band for field, band in BANDS.items() if mac in (metrics.stations.get(field) or {})
        ) or None
    band = metrics.stations.get("wifi_24" if key.endswith("_24") else "wifi_5")
    return band.get(mac) if band is not None else None


def _channel_value(metrics: RouterMetrics, channel_id: tuple[str, int], key: str) -> Value:
    channel = (metrics.channels or {}).get(channel_id)
    return channel.values[key] if channel else None


async def async_setup_entry(
    hass: HomeAssistant, entry: PresenceEntry, async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Register router metrics and discover optional DOCSIS channel entities."""
    diagnostics = DiagnosticsCoordinator(hass, entry)
    device = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)}, name="PŸUR Kabelbox",
        manufacturer="Sagemcom", model="F@st 3896-15",
        configuration_url=entry.runtime_data.router.origin,
    )
    selected = entry.options.get(CONF_DEVICES, {})
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}:client:"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id.startswith(prefix) and entity.unique_id[len(prefix):].rsplit(":", 1)[0] not in selected:
            registry.async_remove(entity.entity_id)

    entities = []
    for description in SUMMARY:
        key = description.key
        coordinator = diagnostics
        if key == "active_devices":
            coordinator = entry.runtime_data
            value = _active_device_count
        elif key == "known_devices":
            coordinator = entry.runtime_data
            value = len
        else:
            value = partial(_summary_value, key=key)
        entities.append(RouterSensor(coordinator, entry.entry_id, device, description, value))

    for mac, name in selected.items():
        for key, field in CLIENT_FIELDS.items():
            value = partial(_host_value, mac=mac, field=field)
            entities.append(RouterSensor(
                entry.runtime_data, entry.entry_id, device, _description(key), value,
                f"client:{mac}:", {"client": name},
            ))
        for key in CLIENT_WIFI:
            entities.append(RouterSensor(
                diagnostics, entry.entry_id, device, _description(key),
                partial(_wifi_value, mac=mac, key=key), f"client:{mac}:", {"client": name},
            ))
    async_add_entities(entities)

    seen: set[tuple[str, int]] = set()

    @callback
    def add_channels() -> None:
        channels = diagnostics.data.channels if diagnostics.data else None
        new_entities = []
        for channel_id in sorted((channels or {}).keys() - seen):
            direction, number = channel_id
            for key in channels[channel_id].values:
                description = CHANNEL_DESCRIPTIONS[key]
                new_entities.append(RouterSensor(
                    diagnostics, entry.entry_id, device, description,
                    partial(_channel_value, channel_id=channel_id, key=key),
                    f"{direction}:{number}:", {"channel": str(number)},
                    translation_key=f"{direction}_{key}",
                ))
            seen.add(channel_id)
        if new_entities:
            async_add_entities(new_entities)

    entry.async_on_unload(diagnostics.async_add_listener(add_channels))
    entry.async_create_background_task(hass, diagnostics.async_refresh(), "Fetch PŸUR diagnostics")


class RouterSensor(CoordinatorEntity, SensorEntity):
    """Expose one value from a presence or diagnostics snapshot."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: DataUpdateCoordinator, entry_id: str, device: DeviceInfo,
        description: SensorEntityDescription, value: Callable[[object], Value],
        prefix: str = "", placeholders: dict[str, str] | None = None,
        translation_key: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = device
        self._attr_unique_id = f"{entry_id}:{prefix}{description.key}"
        if placeholders is not None:
            self._attr_translation_placeholders = placeholders
        if translation_key is not None:
            self._attr_translation_key = translation_key
        self._value = value

    @property
    def native_value(self) -> Value:
        data = self.coordinator.data
        return self._value(data) if data is not None else None

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None
