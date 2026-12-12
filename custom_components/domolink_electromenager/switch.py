"""Switch platform for DomoLink Électroménager."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_SET_CHILD_LOCK,
    DOMAIN,
)
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity, build_hub_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager switches for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[SwitchEntity] = [DomoLinkElectroSidebarSwitch(coordinator)]

    for uid, device in (coordinator.data or {}).items():
        if device.supports_power:
            entities.append(DomoLinkPowerSwitch(coordinator, uid))
        if device.child_lock is not None:
            entities.append(DomoLinkChildLockSwitch(coordinator, uid))

    async_add_entities(entities)


class DomoLinkElectroSidebarSwitch(
    CoordinatorEntity[DomoLinkElectroCoordinator], SwitchEntity
):
    """Configuration switch toggling the DomoLink Électroménager sidebar panel."""

    _attr_has_entity_name = True
    _attr_name = "Panneau Barre Latérale"
    _attr_icon = "mdi:dock-left"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: DomoLinkElectroCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_sidebar_panel"

    @property
    def device_info(self) -> DeviceInfo:
        return build_hub_device_info(self.coordinator)

    @property
    def is_on(self) -> bool:
        return self.coordinator.show_sidebar_panel

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_sidebar_panel(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_sidebar_panel(False)


class DomoLinkPowerSwitch(DomoLinkElectroEntity, SwitchEntity):
    """Power switch for an appliance supporting power on/off."""

    _attr_name = "Alimentation"
    _attr_icon = "mdi:power"

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "power")

    @property
    def is_on(self) -> bool | None:
        dev = self.appliance
        if dev is None:
            return None
        if dev.is_on is not None:
            return dev.is_on
        return dev.state not in {"idle", "offline"}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_POWER_ON)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_POWER_OFF)


class DomoLinkChildLockSwitch(DomoLinkElectroEntity, SwitchEntity):
    """Child lock switch for an appliance supporting child_lock."""

    _attr_name = "Sécurité enfant"
    _attr_icon = "mdi:lock-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "child_lock")

    @property
    def is_on(self) -> bool | None:
        dev = self.appliance
        return dev.child_lock if dev is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_CHILD_LOCK, {"enabled": True}
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_CHILD_LOCK, {"enabled": False}
        )
