"""Shared base entity and device info helpers for DomoLink Électroménager."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import BRANDS, DOMAIN
from .coordinator import DomoLinkElectroCoordinator
from .models import ApplianceDevice


def build_hub_device_info(coordinator: DomoLinkElectroCoordinator) -> DeviceInfo:
    """Return DeviceInfo for the integration entry hub."""
    brand_meta = BRANDS.get(coordinator.brand, {})
    manufacturer = str(brand_meta.get("short", coordinator.brand))
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.entry.entry_id)},
        name=coordinator.entry.title or str(brand_meta.get("name", coordinator.brand)),
        manufacturer=manufacturer,
        model="Hub",
    )


def build_appliance_device_info(
    coordinator: DomoLinkElectroCoordinator,
    appliance: ApplianceDevice,
) -> DeviceInfo:
    """Return DeviceInfo for an individual appliance."""
    hub_device_id = getattr(coordinator, "hub_device_id", None)
    if hub_device_id:
        return DeviceInfo(
            identifiers={(DOMAIN, appliance.uid)},
            name=appliance.name,
            manufacturer=appliance.brand_display,
            model=appliance.model,
            suggested_area=appliance.room,
            via_device_id=hub_device_id,
        )
    return DeviceInfo(
        identifiers={(DOMAIN, appliance.uid)},
        name=appliance.name,
        manufacturer=appliance.brand_display,
        model=appliance.model,
        suggested_area=appliance.room,
        via_device=(DOMAIN, coordinator.entry.entry_id),
    )


class DomoLinkElectroEntity(CoordinatorEntity[DomoLinkElectroCoordinator]):
    """Base entity for all appliance-level entities."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self._appliance_uid = appliance_uid
        self._attr_unique_id = f"{appliance_uid}_{key}"

    @property
    def appliance(self) -> ApplianceDevice | None:
        """Return the current ApplianceDevice from coordinator data."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._appliance_uid)

    @property
    def available(self) -> bool:
        """Return True if coordinator succeeded and appliance is present."""
        dev = self.appliance
        return super().available and dev is not None and dev.online

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return DeviceInfo for this appliance."""
        dev = self.appliance
        if dev is None:
            return None
        return build_appliance_device_info(self.coordinator, dev)
