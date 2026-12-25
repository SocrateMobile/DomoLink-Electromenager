"""DataUpdateCoordinator for DomoLink Électroménager."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .adapters.base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter
from .const import (
    CMD_SET_VOLUME,
    CMD_VOLUME_DOWN,
    CMD_VOLUME_UP,
    CONF_BRAND,
    CONF_POLL_INTERVAL,
    CONF_SHOW_SIDEBAR_PANEL,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_SHOW_SIDEBAR_PANEL,
    DOMAIN,
)
from .models import ApplianceDevice

_LOGGER = logging.getLogger(__name__)

# Per-brand default poll intervals (seconds) to respect strict cloud rate limits
BRAND_DEFAULT_POLL_INTERVAL: dict[str, int] = {
    "home_connect": 900,  # Home Connect enforces 1,000 REST requests/day (SSE handles real-time)
}


def _build_adapter(
    brand: str,
    session: aiohttp.ClientSession,
    config: dict[str, Any],
    entry_id: str,
) -> BaseApplianceAdapter:
    """Instantiate the brand adapter lazily to avoid circular/missing-module import issues."""
    from .adapters import create_adapter  # noqa: PLC0415

    return create_adapter(brand, session, config, entry_id)


class DomoLinkElectroCoordinator(DataUpdateCoordinator[dict[str, ApplianceDevice]]):
    """Coordinator managing polling, commands, push updates, and sidebar state."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        adapter: BaseApplianceAdapter | None = None,
    ) -> None:
        self.entry = entry
        self.brand: str = str(entry.data.get(CONF_BRAND, ""))
        brand_default_poll = BRAND_DEFAULT_POLL_INTERVAL.get(
            self.brand, DEFAULT_POLL_INTERVAL
        )
        poll_interval = int(
            entry.options.get(
                CONF_POLL_INTERVAL,
                entry.data.get(CONF_POLL_INTERVAL, brand_default_poll),
            )
        )
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{self.brand}_{entry.entry_id}",
            update_interval=timedelta(seconds=max(10, poll_interval)),
        )
        if adapter is not None:
            self.adapter = adapter
        else:
            session = async_get_clientsession(hass)
            self.adapter = _build_adapter(
                self.brand,
                session,
                dict(entry.data),
                entry.entry_id,
            )

    @property
    def show_sidebar_panel(self) -> bool:
        """Return whether the sidebar panel is enabled for this entry."""
        if CONF_SHOW_SIDEBAR_PANEL in self.entry.options:
            return bool(self.entry.options[CONF_SHOW_SIDEBAR_PANEL])
        return bool(
            self.entry.data.get(CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL)
        )

    async def async_set_sidebar_panel(self, enabled: bool) -> None:
        """Persist sidebar panel preference in entry.options and sync the HA sidebar."""
        from . import async_sync_sidebar_panel  # noqa: PLC0415

        new_options = dict(self.entry.options)
        new_options[CONF_SHOW_SIDEBAR_PANEL] = bool(enabled)
        self.hass.config_entries.async_update_entry(self.entry, options=new_options)

        registry = self.hass.data.get(DOMAIN, {}).get("registry")
        should_show = (
            registry.any_sidebar_enabled() if registry is not None else bool(enabled)
        )
        await async_sync_sidebar_panel(self.hass, should_show)
        self.async_update_listeners()

    async def _async_update_data(self) -> dict[str, ApplianceDevice]:
        """Fetch latest appliances from the brand adapter."""
        try:
            devices = await self.adapter.async_fetch_appliances()
        except AdapterAuthError as err:
            _LOGGER.debug("Auth error for %s, attempting re-authentication", self.brand)
            try:
                updated_fields = await self.adapter.async_authenticate()
                if updated_fields:
                    new_data = {**self.entry.data, **updated_fields}
                    self.hass.config_entries.async_update_entry(
                        self.entry, data=new_data
                    )
                devices = await self.adapter.async_fetch_appliances()
            except AdapterAuthError as retry_err:
                raise ConfigEntryAuthFailed(str(retry_err)) from retry_err
            except (AdapterConnectionError, aiohttp.ClientError) as retry_conn_err:
                raise UpdateFailed(str(retry_conn_err)) from retry_conn_err
        except (AdapterConnectionError, aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Communication error with {self.brand}: {err}") from err

        return {dev.uid: dev for dev in devices}

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        """Execute a normalized command on an appliance and refresh immediately."""
        target_id = appliance_id
        dev = self.data.get(appliance_id) if self.data else None
        if dev is not None:
            target_id = dev.native_id

        try:
            await self.adapter.async_execute_command(target_id, command, params)
        except ValueError:
            if command in (CMD_VOLUME_UP, CMD_VOLUME_DOWN) and dev is not None:
                cur_pct = dev.extra.get("volume_pct")
                if cur_pct is None and dev.extra.get("volume_level") is not None:
                    cur_pct = int(round(float(dev.extra["volume_level"]) * 100))
                cur = int(cur_pct) if cur_pct is not None else 20
                step = 3 if command == CMD_VOLUME_UP else -3
                new_pct = max(0, min(100, cur + step))
                await self.adapter.async_execute_command(
                    target_id, CMD_SET_VOLUME, {"volume_pct": new_pct}
                )
            else:
                raise
        await self.async_request_refresh()

    async def async_start_push_listener(self) -> None:
        """Start optional real-time push listener if supported by the adapter."""
        try:
            await self.adapter.async_start_push_listener(self._handle_push_update)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.warning("Push listener stopped for %s: %s", self.brand, err)

    def _handle_push_update(self, device: ApplianceDevice) -> None:
        """Merge a pushed ApplianceDevice update into coordinator data."""
        current = dict(self.data or {})
        current[device.uid] = device
        self.async_set_updated_data(current)

    async def async_shutdown(self) -> None:
        """Close adapter connections and shut down coordinator."""
        try:
            await self.adapter.async_close()
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Error closing adapter %s: %s", self.brand, err)
        if hasattr(super(), "async_shutdown"):
            await super().async_shutdown()
