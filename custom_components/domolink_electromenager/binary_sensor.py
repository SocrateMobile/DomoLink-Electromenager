"""Binary sensor platform for DomoLink Électroménager."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import ApplianceDevice


@dataclass(frozen=True, kw_only=True)
class DomoLinkBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a DomoLink appliance binary sensor."""

    is_on_fn: Callable[[ApplianceDevice], bool | None]
    exists_fn: Callable[[ApplianceDevice], bool] = lambda _: True
    requires_online: bool = True


BINARY_SENSOR_DESCRIPTIONS: tuple[DomoLinkBinarySensorDescription, ...] = (
    DomoLinkBinarySensorDescription(
        key="online",
        name="Connectivité",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda d: d.online,
        requires_online=False,
    ),
    DomoLinkBinarySensorDescription(
        key="door_open",
        name="Porte",
        device_class=BinarySensorDeviceClass.DOOR,
        is_on_fn=lambda d: d.door_open,
        exists_fn=lambda d: d.door_open is not None,
    ),
    DomoLinkBinarySensorDescription(
        key="remote_start_ready",
        name="Démarrage à distance",
        icon="mdi:remote",
        is_on_fn=lambda d: d.remote_start_ready,
        exists_fn=lambda d: d.remote_start_ready is not None,
    ),
    DomoLinkBinarySensorDescription(
        key="problem",
        name="Alerte",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda d: bool(d.alerts)
        or any(c.remaining_pct <= 15 for c in d.consumables),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager binary sensors for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[BinarySensorEntity] = []
    for uid, device in (coordinator.data or {}).items():
        for desc in BINARY_SENSOR_DESCRIPTIONS:
            if desc.exists_fn(device):
                entities.append(DomoLinkApplianceBinarySensor(coordinator, uid, desc))

    async_add_entities(entities)


class DomoLinkApplianceBinarySensor(DomoLinkElectroEntity, BinarySensorEntity):
    """Binary sensor entity for an ApplianceDevice."""

    entity_description: DomoLinkBinarySensorDescription

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        description: DomoLinkBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, appliance_uid, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        if not self.entity_description.requires_online:
            return self.coordinator.last_update_success and self.appliance is not None
        return super().available

    @property
    def is_on(self) -> bool | None:
        dev = self.appliance
        if dev is None:
            return None
        return self.entity_description.is_on_fn(dev)
