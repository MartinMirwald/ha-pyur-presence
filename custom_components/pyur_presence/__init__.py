"""Home Assistant integration for local PŸUR cable box presence."""

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Host, InvalidAuth, Router, RouterError

DOMAIN = "pyur_presence"
CONF_DEVICES = "devices"
CONF_POLL_INTERVALS = "poll_intervals"
DEFAULT_POLL_INTERVAL = 30
MIN_POLL_INTERVAL = 5
MAX_POLL_INTERVAL = 3600
PLATFORMS = [Platform.DEVICE_TRACKER, Platform.SENSOR]
LOGGER = logging.getLogger(__name__)


class PresenceCoordinator(DataUpdateCoordinator[dict[str, Host]]):
    """Refresh the cable box's host list."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, router: Router) -> None:
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=DEFAULT_POLL_INTERVAL),
        )
        self.router = router
        saved = entry.options.get(CONF_POLL_INTERVALS, {})
        self.tracker_intervals = {
            mac: saved.get(mac, DEFAULT_POLL_INTERVAL)
            for mac in entry.options.get(CONF_DEVICES, {})
        }
        self.tracker_hosts: dict[str, Host | None] = {}
        self._tracker_deadlines: dict[str, int] = {}
        self._requested_trackers: set[str] = set()

    async def async_request_tracker_refresh(self, mac: str) -> None:
        """Include a manually refreshed tracker in the next shared request."""
        self._requested_trackers.add(mac)
        await self.async_request_refresh()

    async def _async_update_data(self) -> dict[str, Host]:
        try:
            hosts = await self.hass.async_add_executor_job(self.router.get_hosts)
        except InvalidAuth as error:
            raise ConfigEntryAuthFailed from error
        except RouterError as error:
            self.update_interval = timedelta(
                seconds=min([DEFAULT_POLL_INTERVAL, *self.tracker_intervals.values()])
            )
            raise UpdateFailed(str(error)) from error

        # Match Home Assistant's whole-second scheduling base.
        now = int(self.hass.loop.time())
        for mac, interval in self.tracker_intervals.items():
            if (
                not self.last_update_success
                or mac in self._requested_trackers
                or self._tracker_deadlines.get(mac, now) <= now
            ):
                self.tracker_hosts[mac] = hosts.get(mac)
                self._tracker_deadlines[mac] = now + interval
        self._requested_trackers.clear()
        next_poll = min(self._tracker_deadlines.values(), default=now + DEFAULT_POLL_INTERVAL)
        self.update_interval = timedelta(seconds=max(1, next_poll - now))
        return hosts


type PresenceEntry = ConfigEntry[PresenceCoordinator]


def router_device_info(entry: PresenceEntry) -> DeviceInfo:
    """Group the trackers and diagnostic sensors under the same cable box."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="PŸUR Kabelbox",
        manufacturer="Sagemcom",
        model="F@st 3896-15",
        configuration_url=entry.runtime_data.router.origin,
    )


async def async_setup_entry(hass: HomeAssistant, entry: PresenceEntry) -> bool:
    """Set up polling and the selected devices."""
    address = entry.data[CONF_HOST]
    password = entry.data[CONF_PASSWORD]
    router = await hass.async_add_executor_job(Router, address, password)
    coordinator = PresenceCoordinator(hass, entry, router)
    try:
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await hass.async_add_executor_job(router.close)
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PresenceEntry) -> bool:
    """Unload the trackers and end the router session."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await hass.async_add_executor_job(entry.runtime_data.router.close)
    return True
