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
    BRANDS,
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
from .cold_monitor import async_get_cold_monitor, async_persist_cold_monitor
from .models import ApplianceCategory, ApplianceDevice
from .prefs import get_cached_user_prefs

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
        if self.brand == "home_connect" and poll_interval < 600:
            poll_interval = brand_default_poll
        self._base_poll_interval: int = max(10, poll_interval)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{self.brand}_{entry.entry_id}",
            update_interval=timedelta(seconds=self._base_poll_interval),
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
        self.adapter.hass = hass
        self._prev_states: dict[str, str] = {}
        self._prev_alerts: dict[str, set[str]] = {}
        self._started_empty: bool = False
        self._started_offline_uids: set[str] = set()
        self._first_poll_done: bool = False
        self._cache_store: Any = None
        try:
            from homeassistant.helpers.storage import Store  # noqa: PLC0415

            self._cache_store = Store(hass, 1, f"{DOMAIN}.devices_cache.{entry.entry_id}")
        except Exception:
            self._cache_store = None

    async def _async_save_devices_cache(self, devices: list[ApplianceDevice]) -> None:
        """Persist a minimal snapshot of known appliances so they stay visible during 429 pauses."""
        if self._cache_store is None or not devices:
            return
        payload = [
            {
                "uid": d.uid,
                "entry_id": d.entry_id,
                "native_id": d.native_id,
                "brand": d.brand,
                "brand_display": d.brand_display,
                "adapter": d.adapter,
                "model": d.model,
                "name": d.name,
                "category": d.category.value if hasattr(d.category, "value") else str(d.category),
                "room": d.room,
                "connection_mode": d.connection_mode,
            }
            for d in devices
        ]
        try:
            await self._cache_store.async_save({"devices": payload})
        except Exception as err:
            _LOGGER.debug("Failed to persist devices cache for %s: %s", self.brand, err)

    async def _async_load_cached_devices_offline(self) -> dict[str, ApplianceDevice]:
        """Restore cached appliances as greyed-out offline cards during API rate-limit pauses."""
        if self._cache_store is None:
            return {}
        try:
            stored = await self._cache_store.async_load()
        except Exception:
            return {}
        raw_list = stored.get("devices") if isinstance(stored, dict) else None
        if not isinstance(raw_list, list):
            return {}
        resume_hhmm = getattr(self.adapter, "rate_limit_resume_hhmm", None)
        out: dict[str, ApplianceDevice] = {}
        for item in raw_list:
            if not isinstance(item, dict) or not item.get("uid"):
                continue
            try:
                cat = ApplianceCategory(str(item.get("category") or "other"))
            except ValueError:
                cat = ApplianceCategory.OTHER
            extra: dict[str, Any] = {"cached_placeholder": True}
            if resume_hhmm:
                extra["rate_limited_until"] = resume_hhmm
            dev = ApplianceDevice(
                uid=str(item["uid"]),
                entry_id=str(item.get("entry_id") or self.entry.entry_id),
                native_id=str(item.get("native_id") or ""),
                brand=str(item.get("brand") or self.brand),
                brand_display=str(item.get("brand_display") or self.brand),
                adapter=str(item.get("adapter") or ""),
                model=str(item.get("model") or ""),
                name=str(item.get("name") or "Appareil"),
                category=cat,
                room=item.get("room"),
                connection_mode=str(item.get("connection_mode") or "cloud_rest"),
                online=False,
                state="offline",
                extra=extra,
            )
            out[dev.uid] = dev
        return out

    @property
    def is_local_hub(self) -> bool:
        """Return True if this hub communicates directly with a local LAN device (which may be powered off)."""
        meta = BRANDS.get(self.brand, {})
        if str(meta.get("auth", "")) == "local_only":
            return True
        if bool(self.entry.data.get("use_local")) or bool(
            meta.get("supports_local") and self.entry.data.get("host")
        ):
            return True
        return False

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
        except (AdapterConnectionError, aiohttp.ClientError, TimeoutError, OSError) as err:
            if self.is_local_hub:
                _LOGGER.debug(
                    "Local device %s unreachable (likely powered off): %s",
                    self.brand,
                    err,
                )
                fallback = await self._async_build_powered_off_fallback()
                if not self._first_poll_done:
                    self._first_poll_done = True
                    self._started_empty = len(
                        {u: d for u, d in fallback.items() if not d.extra.get("cached_placeholder")}
                    ) == 0
                return fallback
            raise UpdateFailed(f"Communication error with {self.brand}: {err}") from err

        result = {dev.uid: dev for dev in devices}
        resume_hhmm = getattr(self.adapter, "rate_limit_resume_hhmm", None)
        if result:
            await self._async_save_devices_cache(devices)
            if resume_hhmm:
                for dev in result.values():
                    dev.online = False
                    dev.state = "offline"
                    dev.extra["rate_limited_until"] = resume_hhmm
        else:
            cached = await self._async_load_cached_devices_offline()
            if cached:
                result = cached

        live_devices = {
            uid: d for uid, d in result.items() if not d.extra.get("cached_placeholder")
        }
        if not self._first_poll_done:
            self._first_poll_done = True
            self._started_empty = len(live_devices) == 0
            self._started_offline_uids = {
                uid for uid, d in live_devices.items() if not d.online
            }
        else:
            recovered_offline = {
                uid
                for uid in self._started_offline_uids
                if uid in live_devices and live_devices[uid].online
            }
            if (self._started_empty and live_devices) or recovered_offline:
                # Hub started empty (e.g. 429 cooldown) or a bridge device (e.g. LocalThings /
                # manual_power) was offline at boot before its source integration loaded:
                # reload entry once so all dynamic HA platform entities are registered.
                self._started_empty = False
                self._started_offline_uids -= recovered_offline
                if hasattr(self.hass, "async_create_task") and hasattr(self.hass, "config_entries"):
                    _LOGGER.info(
                        "Devices became available for %s after initial startup; reloading entry to register entities.",
                        self.brand,
                    )
                    self.hass.async_create_task(
                        self.hass.config_entries.async_reload(self.entry.entry_id)
                    )
        self._adjust_adaptive_poll_interval(result)
        await self._async_run_cold_monitoring(result)
        await self._async_process_notifications(result)
        return result

    async def _async_build_powered_off_fallback(self) -> dict[str, ApplianceDevice]:
        """Return existing or cached local devices cleanly marked as powered off (not in error)."""
        source: dict[str, ApplianceDevice] = {}
        if self.data:
            source = dict(self.data)
        else:
            source = await self._async_load_cached_devices_offline()
        for dev in source.values():
            dev.online = False
            dev.state = "off"
            dev.is_on = False
            dev.program_phase = "Éteint"
            dev.power_w = 0.0 if dev.power_w is not None else None
        return source

    def _adjust_adaptive_poll_interval(
        self, devices: dict[str, ApplianceDevice]
    ) -> None:
        """Eco adaptive polling (DomoLink-Tado style): slow down cloud polling when all devices are idle."""
        if not devices:
            return
        all_local = all(d.connection_mode == "local" for d in devices.values())
        if all_local:
            return
        active_states = {"running", "cleaning", "preheating", "delayed"}
        any_active = any(d.state in active_states for d in devices.values())
        if any_active:
            target = self._base_poll_interval
        else:
            eco_cap = 3600 if self.brand == "home_connect" else 1800
            target = min(eco_cap, max(self._base_poll_interval, self._base_poll_interval * 3))
        new_delta = timedelta(seconds=target)
        if self.update_interval != new_delta:
            _LOGGER.debug(
                "Adaptive poll for %s: %ds (active=%s)",
                self.brand,
                target,
                any_active,
            )
            self.update_interval = new_delta

    async def _async_run_cold_monitoring(
        self, devices: dict[str, ApplianceDevice]
    ) -> None:
        """Record temperature history & detect rapid/long-term drift on refrigeration appliances."""
        fridges = [
            d for d in devices.values() if d.category == ApplianceCategory.REFRIGERATION
        ]
        if not fridges:
            return
        monitor = await async_get_cold_monitor(self.hass)
        for dev in fridges:
            cold_alerts, health = monitor.record_and_analyze(dev)
            if health:
                dev.extra["cold_health"] = health
            if cold_alerts:
                existing_codes = {a.code for a in dev.alerts}
                for al in cold_alerts:
                    if al.code not in existing_codes:
                        dev.alerts.append(al)
                        existing_codes.add(al.code)
        await async_persist_cold_monitor(self.hass)

    async def _async_process_notifications(
        self, devices: dict[str, ApplianceDevice]
    ) -> None:
        """Emit optional HA mobile notifications on cycle completion or new alerts."""
        prefs = get_cached_user_prefs(self.hass)
        notif = prefs.get("notifications") or {}
        enabled = bool(notif.get("enabled"))
        service_full = str(notif.get("service") or "").strip()
        on_finished = bool(notif.get("on_finished", True))
        on_alert = bool(notif.get("on_alert", True))

        active_states = {"running", "cleaning", "preheating", "delayed"}

        for uid, dev in devices.items():
            prev_state = self._prev_states.get(uid)
            prev_alert_codes = self._prev_alerts.get(uid)
            cur_alert_codes = {a.code for a in (dev.alerts or [])}

            if enabled and service_full:
                if (
                    on_finished
                    and prev_state in active_states
                    and dev.state == "finished"
                ):
                    await self._async_send_notification(
                        service_full,
                        f"Cycle terminé — {dev.name}",
                        f"{dev.name} ({dev.brand_display}) a terminé son cycle"
                        + (f" ({dev.program_name})." if dev.program_name else "."),
                    )

                if on_alert and prev_alert_codes is not None:
                    new_alerts = [
                        a for a in (dev.alerts or []) if a.code not in prev_alert_codes
                    ]
                    if new_alerts:
                        msgs = ", ".join(a.message for a in new_alerts)
                        await self._async_send_notification(
                            service_full,
                            f"Alerte — {dev.name}",
                            f"{dev.name} ({dev.brand_display}) : {msgs}",
                        )

            self._prev_states[uid] = dev.state
            self._prev_alerts[uid] = cur_alert_codes

    async def _async_send_notification(
        self, service_full: str, title: str, message: str
    ) -> None:
        services = getattr(self.hass, "services", None)
        if services is None or not hasattr(services, "async_call"):
            return
        domain, _, srv = service_full.partition(".")
        if not srv:
            domain, srv = "notify", domain
        try:
            await services.async_call(
                domain,
                srv,
                {"title": title, "message": message},
                blocking=False,
            )
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.warning("Notification %s failed: %s", service_full, err)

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

        # Enforce optional per-device volume safety ceiling (v1.7.0)
        prefs = get_cached_user_prefs(self.hass)
        vol_cap = (prefs.get("volume_caps") or {}).get(appliance_id)
        if vol_cap is not None:
            cap = max(10, min(100, int(vol_cap)))
            if command == CMD_SET_VOLUME:
                params = dict(params or {})
                if "volume_pct" in params and params["volume_pct"] is not None:
                    params["volume_pct"] = min(cap, int(round(float(params["volume_pct"]))))
                if "volume_level" in params and params["volume_level"] is not None:
                    params["volume_level"] = min(cap / 100.0, float(params["volume_level"]))
                if "volume" in params and params["volume"] is not None:
                    v = float(params["volume"])
                    params["volume"] = min(cap / 100.0, v) if v <= 1.0 else min(cap, int(round(v)))
            elif command == CMD_VOLUME_UP and dev is not None:
                cur_pct = dev.extra.get("volume_pct")
                if cur_pct is None and dev.extra.get("volume_level") is not None:
                    cur_pct = int(round(float(dev.extra["volume_level"]) * 100))
                if cur_pct is not None and int(cur_pct) >= cap:
                    _LOGGER.info(
                        "Volume up blocked for %s: already at safety cap %d%%",
                        appliance_id,
                        cap,
                    )
                    return

        try:
            await self.adapter.async_execute_command(target_id, command, params)
        except ValueError:
            if command in (CMD_VOLUME_UP, CMD_VOLUME_DOWN) and dev is not None:
                cur_pct = dev.extra.get("volume_pct")
                if cur_pct is None and dev.extra.get("volume_level") is not None:
                    cur_pct = int(round(float(dev.extra["volume_level"]) * 100))
                cur = int(cur_pct) if cur_pct is not None else 20
                step = 3 if command == CMD_VOLUME_UP else -3
                upper = int(vol_cap) if vol_cap is not None else 100
                new_pct = max(0, min(upper, cur + step))
                await self.adapter.async_execute_command(
                    target_id, CMD_SET_VOLUME, {"volume_pct": new_pct}
                )
            else:
                raise
        # After a user command, restore responsive polling & bypass push-first cache once
        base_poll = getattr(self, "_base_poll_interval", None)
        if base_poll is not None:
            self.update_interval = timedelta(seconds=base_poll)
        if hasattr(self.adapter, "_last_full_rest_sync"):
            self.adapter._last_full_rest_sync = 0.0
        await self.async_request_refresh()

    async def async_start_push_listener(self) -> None:
        """Start optional real-time push listener if supported by the adapter."""
        try:
            await self.adapter.async_start_push_listener(self._handle_push_update)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.warning("Push listener stopped for %s: %s", self.brand, err)

    def _handle_push_update(self, device: ApplianceDevice) -> None:
        """Merge a pushed ApplianceDevice update into coordinator data and trigger notifications."""
        current = dict(self.data or {})
        current[device.uid] = device
        self.async_set_updated_data(current)
        if hasattr(self.hass, "async_create_task"):
            self.hass.async_create_task(self._async_process_notifications(current))

    async def async_shutdown(self) -> None:
        """Close adapter connections and shut down coordinator."""
        try:
            await self.adapter.async_close()
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Error closing adapter %s: %s", self.brand, err)
        if hasattr(super(), "async_shutdown"):
            await super().async_shutdown()
