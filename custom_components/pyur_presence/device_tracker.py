"""Expose selected devices from the cable box as presence trackers."""

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import CONF_DEVICES, PresenceCoordinator, PresenceEntry, router_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PresenceEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selected trackers and remove entities deselected in options."""
    selected = entry.options.get(CONF_DEVICES, {})
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}:"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            entity.domain == Platform.DEVICE_TRACKER
            and entity.unique_id.startswith(prefix)
            and entity.unique_id[len(prefix):] not in selected
        ):
            registry.async_remove(entity.entity_id)
    async_add_entities(
        PresenceTracker(entry, mac, name) for mac, name in selected.items()
    )


class PresenceTracker(CoordinatorEntity[PresenceCoordinator], ScannerEntity):
    """Map the router's active flag to Home Assistant presence."""

    _attr_source_type = SourceType.ROUTER
    _attr_entity_registry_enabled_default = True

    def __init__(self, entry: PresenceEntry, mac: str, name: str) -> None:
        super().__init__(entry.runtime_data)
        self.mac = mac
        self.tracker_id = f"{entry.entry_id}:{mac}"
        self._attr_name = name
        self._attr_device_info = router_device_info(entry)

    @property
    def unique_id(self) -> str:
        return self.tracker_id

    @property
    def is_connected(self) -> bool:
        host = self.coordinator.tracker_hosts.get(self.mac)
        return host is not None and host.active

    @property
    def ip_address(self) -> str | None:
        host = self.coordinator.tracker_hosts.get(self.mac)
        return host.ip if host else None

    async def async_update(self) -> None:
        """Refresh this tracker's state when requested by Home Assistant."""
        if self.enabled:
            await self.coordinator.async_request_tracker_refresh(self.mac)
