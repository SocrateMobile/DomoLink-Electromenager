"""Home Connect (Bosch / Siemens / Neff / Gaggenau) adapter."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import logging
import time
from typing import Any, Callable, Coroutine

import aiohttp

_LOGGER = logging.getLogger(__name__)

from ..const import (
    CMD_DOCK_RETURN,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_SET_CHILD_LOCK,
    CMD_SET_DELAY_START,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

DEFAULT_API_BASE = "https://api.home-connect.com/api"
CHINA_API_BASE = "https://api.home-connect.cn/api"
OAUTH_DEVICE_AUTH_URL = "https://api.home-connect.com/security/oauth/device_authorization"
OAUTH_TOKEN_URL = "https://api.home-connect.com/security/oauth/token"
WS_ENDPOINT = "wss://reu.sdws.homeconnectegw.com:443/ws"

_CATEGORY_MAP: dict[str, ApplianceCategory] = {
    "washer": ApplianceCategory.LAUNDRY,
    "dryer": ApplianceCategory.LAUNDRY,
    "washerdryer": ApplianceCategory.LAUNDRY,
    "dishwasher": ApplianceCategory.DISHWASHER,
    "oven": ApplianceCategory.COOKING,
    "hob": ApplianceCategory.COOKING,
    "cooktop": ApplianceCategory.COOKING,
    "hood": ApplianceCategory.COOKING,
    "microwave": ApplianceCategory.COOKING,
    "warmingdrawer": ApplianceCategory.COOKING,
    "cookprocessor": ApplianceCategory.COOKING,
    "foodthermometer": ApplianceCategory.COOKING,
    "fridgefreezer": ApplianceCategory.REFRIGERATION,
    "refrigerator": ApplianceCategory.REFRIGERATION,
    "freezer": ApplianceCategory.REFRIGERATION,
    "winecooler": ApplianceCategory.REFRIGERATION,
    "coffeemaker": ApplianceCategory.COFFEE,
    "cleaningrobot": ApplianceCategory.ROBOT_VACUUM,
    "airconditioner": ApplianceCategory.AIR_TREATMENT,
    "airpurifier": ApplianceCategory.AIR_TREATMENT,
}

_FALLBACK_PROGRAMS: dict[ApplianceCategory, list[str]] = {
    ApplianceCategory.LAUNDRY: ["Cotton", "Eco4060", "EasyCare", "Mix", "DelicatesSilk", "Wool", "Quick15"],
    ApplianceCategory.DISHWASHER: ["Eco50", "Auto2", "Intensiv70", "Kurz60", "Glas40", "PreRinse"],
    ApplianceCategory.COOKING: ["HotAir", "TopBottomHeating", "PizzaSetting", "GrillLargeArea", "PreHeating"],
    ApplianceCategory.COFFEE: ["Espresso", "Coffee", "Cappuccino", "LatteMacchiato", "EspressoMacchiato"],
    ApplianceCategory.ROBOT_VACUUM: ["Auto", "Silent", "Turbo", "Docking"],
    ApplianceCategory.AIR_TREATMENT: ["Auto", "Cool", "Heat", "Dry", "FanOnly"],
}

_OPTION_KEY_MAP: dict[str, str] = {
    "spin_speed": "LaundryCare.Washer.Option.SpinSpeed",
    "temperature": "LaundryCare.Washer.Option.Temperature",
    "dryness_level": "LaundryCare.Dryer.Option.DryingTarget",
    "vario_speed": "Dishcare.Dishwasher.Option.VarioSpeedPlus",
    "silence_on_demand": "Dishcare.Dishwasher.Option.SilenceOnDemand",
    "extra_dry": "Dishcare.Dishwasher.Option.ExtraDry",
    "hygiene_plus": "Dishcare.Dishwasher.Option.HygienePlus",
    "half_load": "Dishcare.Dishwasher.Option.HalfLoad",
    "intensiv_zone": "Dishcare.Dishwasher.Option.IntensivZone",
    "fast_preheat": "Cooking.Oven.Option.FastPreHeat",
    "coffee_strength": "ConsumerProducts.CoffeeMaker.Option.CoffeeStrength",
    "bean_amount": "ConsumerProducts.CoffeeMaker.Option.BeanAmount",
    "fill_quantity": "ConsumerProducts.CoffeeMaker.Option.FillQuantity",
    "venting_level": "Cooking.Common.Option.Hood.VentingLevel",
    "intensive_level": "Cooking.Common.Option.Hood.IntensiveLevel",
    "cleaning_mode": "ConsumerProducts.CleaningRobot.Option.CleaningMode",
    "suction": "ConsumerProducts.CleaningRobot.Option.SuctionPower",
    "water_flow": "ConsumerProducts.CleaningRobot.Option.WaterFlowRate",
    "fan_speed_mode": "HeatingVentilationAirConditioning.AirConditioner.Option.FanSpeedMode",
    "holiday": "Refrigeration.Common.Setting.VacationMode",
    "vacation_mode": "Refrigeration.Common.Setting.VacationMode",
    "eco_mode": "Refrigeration.Common.Setting.EcoMode",
    "fresh_mode": "Refrigeration.Common.Setting.FreshMode",
    "sabbath_mode": "Refrigeration.Common.Setting.SabbathMode",
    "super_cool": "Refrigeration.Common.Setting.Refrigerator.SuperMode",
    "super_freeze": "Refrigeration.Common.Setting.Freezer.SuperMode",
    "lighting": "BSH.Common.Setting.Lighting",
    "ambient_light": "BSH.Common.Setting.AmbientLightEnabled",
}

_OP_STATE_MAP: dict[str, str] = {
    "inactive": "idle",
    "ready": "idle",
    "delayedstart": "delayed",
    "run": "running",
    "pause": "paused",
    "actionrequired": "paused",
    "finished": "finished",
    "error": "error",
    "aborting": "running",
}


_STATIC_CACHE_TTL = 3600.0  # 1 hour cache for available programs & settings


class HomeConnectAdapter(BaseApplianceAdapter):
    """Adapter for Bosch / Siemens / Neff / Gaggenau Home Connect cloud & local API."""

    brand_key = "home_connect"
    display_name = "Home Connect"
    supports_local = True
    _RATE_LIMIT_UNTIL: dict[str, float] = {}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._program_maps: dict[str, dict[str, str]] = {}
        self._device_categories: dict[str, ApplianceCategory] = {}
        self._avail_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._settings_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._selected_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._last_devices: list[ApplianceDevice] = []
        self._rate_limited_until: float = self._RATE_LIMIT_UNTIL.get(self.entry_id, 0.0)
        self._sse_connected: bool = False
        self._last_sse_activity: float = 0.0
        self._last_full_rest_sync: float = 0.0
        self._active_events: dict[str, dict[str, Any]] = {}

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return f"{host}/api"
        if str(self.config.get(CONF_REGION, "eu")).lower() == "cn":
            return CHINA_API_BASE
        return DEFAULT_API_BASE

    @property
    def rate_limit_resume_hhmm(self) -> str | None:
        """Return local HH:MM resume time while an HTTP 429 cooldown is active."""
        remaining = self._rate_limited_until - time.monotonic()
        if remaining <= 0:
            return None
        return (datetime.now() + timedelta(seconds=remaining)).strftime("%H:%M")

    def _headers(self) -> dict[str, str]:
        token = self.config.get(CONF_TOKEN, "")
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.bsh.sdk.v1+json",
            "Content-Type": "application/vnd.bsh.sdk.v1+json",
        }

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        allow_404: bool = False,
    ) -> dict[str, Any]:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else f"{self._base_url()}{path_or_url}"
        )
        req_headers = headers if headers is not None else self._headers()
        try:
            async with self.session.request(
                method,
                url,
                json=json_body,
                data=data,
                headers=req_headers,
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Home Connect authentication failed (HTTP {resp.status})"
                    )
                if resp.status == 429:
                    retry_after = 600
                    try:
                        retry_after = max(60, int(resp.headers.get("Retry-After", "600")))
                    except (ValueError, TypeError):
                        pass
                    self._rate_limited_until = time.monotonic() + retry_after
                    self._RATE_LIMIT_UNTIL[self.entry_id] = self._rate_limited_until
                    resume_at = (datetime.now() + timedelta(seconds=retry_after)).strftime("%H:%M:%S")
                    _LOGGER.warning(
                        "Home Connect REST rate limit (HTTP 429): pause %ds (reprise prévue vers %s)",
                        retry_after,
                        resume_at,
                    )
                    raise AdapterConnectionError(
                        f"Home Connect rate limit (HTTP 429), retry after {retry_after}s (reprise vers {resume_at})"
                    )
                if allow_404 and resp.status == 404:
                    return {}
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Home Connect API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"data": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(
                f"Home Connect connection error: {err}"
            ) from err

    async def async_start_device_flow(self, client_id: str) -> dict[str, Any]:
        """Start Home Connect OAuth2 Device Authorization Grant (RFC 8628)."""
        payload = await self._request(
            "POST",
            OAUTH_DEVICE_AUTH_URL,
            data={"client_id": client_id, "scope": "IdentifyAppliance Monitor Control Settings"},
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        )
        if not payload.get("device_code") or not payload.get("user_code"):
            raise AdapterAuthError("Home Connect device flow did not return device_code/user_code")
        return payload

    async def async_complete_device_flow(
        self, client_id: str, device_code: str, client_secret: str = ""
    ) -> dict[str, Any]:
        """Exchange an authorized Home Connect device_code for access_token & refresh_token."""
        form: dict[str, Any] = {
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "device_code": device_code,
            "client_id": client_id,
        }
        if client_secret:
            form["client_secret"] = client_secret
        payload = await self._request(
            "POST",
            OAUTH_TOKEN_URL,
            data=form,
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        )
        access_token = payload.get("access_token")
        if not access_token:
            raise AdapterAuthError("Home Connect device flow returned no access_token")
        self.config[CONF_TOKEN] = access_token
        if payload.get("refresh_token"):
            self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
        return {
            CONF_TOKEN: self.config[CONF_TOKEN],
            CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN, ""),
        }

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        token = self.config.get(CONF_TOKEN)
        if refresh_token:
            form: dict[str, Any] = {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            if self.config.get("client_id"):
                form["client_id"] = self.config["client_id"]
            if self.config.get("client_secret"):
                form["client_secret"] = self.config["client_secret"]
            payload = await self._request(
                "POST",
                OAUTH_TOKEN_URL,
                data=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            access_token = payload.get("access_token")
            if not access_token:
                raise AdapterAuthError("Home Connect OAuth2 refresh returned no access_token")
            self.config[CONF_TOKEN] = access_token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            return {
                CONF_TOKEN: self.config[CONF_TOKEN],
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
            }
        if not token:
            raise AdapterAuthError("Missing Home Connect OAuth2 token")
        # Validate direct bearer token against Home Connect API
        if self.entry_id == "config_flow":
            await self._request("GET", "/homeappliances")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        now = time.monotonic()
        shared_until = max(self._rate_limited_until, self._RATE_LIMIT_UNTIL.get(self.entry_id, 0.0))
        if now < shared_until:
            self._rate_limited_until = shared_until
            return list(self._last_devices)

        # Push-first optimization: when SSE stream is alive and recently active, skip REST polling
        # for up to 1 hour (0 REST calls during SSE operation, saving >90% of daily quota).
        if (
            self._sse_connected
            and self._last_devices
            and (now - self._last_sse_activity) < 300.0
            and (now - self._last_full_rest_sync) < _STATIC_CACHE_TTL
        ):
            return list(self._last_devices)

        try:
            data = await self._request("GET", "/homeappliances")
        except AdapterConnectionError as err:
            if time.monotonic() < self._rate_limited_until:
                _LOGGER.warning(
                    "Home Connect rate limit active (%s). Pausing REST polling until cooldown expires to protect daily quota.",
                    err,
                )
                return list(self._last_devices)
            raise

        raw_appliances = data.get("data", {}).get("homeappliances", [])
        devices: list[ApplianceDevice] = []
        try:
            for raw in raw_appliances:
                ha_id = str(raw.get("haId", ""))
                if not ha_id:
                    continue
                connected = bool(raw.get("connected", True))
                if not connected:
                    devices.append(self.normalize_appliance(raw))
                    continue

                status_resp = await self._request(
                    "GET", f"/homeappliances/{ha_id}/status", allow_404=True
                )
                status_items_raw = status_resp.get("data", {}).get("status", [])
                op_state_val = ""
                for st_item in status_items_raw:
                    if isinstance(st_item, dict) and st_item.get("key") == "BSH.Common.Status.OperationState":
                        op_state_val = str(st_item.get("value") or "").rsplit(".", 1)[-1].lower()
                        break

                # Conditional pruning: skip /programs/active when appliance is idle/inactive/ready
                if op_state_val in ("inactive", "ready", "finished"):
                    prog_resp: dict[str, Any] = {}
                else:
                    prog_resp = await self._request(
                        "GET", f"/homeappliances/{ha_id}/programs/active", allow_404=True
                    )
                # Only fetch selected program when no active program is running (cached to save daily quota)
                selected_resp: dict[str, Any] = {}
                if not prog_resp.get("data"):
                    cached_sel = self._selected_cache.get(ha_id)
                    if cached_sel and (now - cached_sel[0]) < _STATIC_CACHE_TTL:
                        selected_resp = cached_sel[1]
                    else:
                        selected_resp = await self._request(
                            "GET", f"/homeappliances/{ha_id}/programs/selected", allow_404=True
                        )
                        self._selected_cache[ha_id] = (now, selected_resp)

                cached_avail = self._avail_cache.get(ha_id)
                if cached_avail and (now - cached_avail[0]) < _STATIC_CACHE_TTL:
                    avail_resp = cached_avail[1]
                else:
                    avail_resp = await self._request(
                        "GET", f"/homeappliances/{ha_id}/programs/available", allow_404=True
                    )
                    self._avail_cache[ha_id] = (now, avail_resp)

                cached_settings = self._settings_cache.get(ha_id)
                if cached_settings and (now - cached_settings[0]) < _STATIC_CACHE_TTL:
                    settings_resp = cached_settings[1]
                else:
                    settings_resp = await self._request(
                        "GET", f"/homeappliances/{ha_id}/settings", allow_404=True
                    )
                    self._settings_cache[ha_id] = (now, settings_resp)

                avail_data = avail_resp.get("data", {})
                avail_progs = avail_data.get("programs") if isinstance(avail_data, dict) else None
                devices.append(
                    self.normalize_appliance(
                        raw,
                        status_items=status_resp.get("data", {}).get("status", []),
                        active_program=prog_resp.get("data", {}),
                        settings_items=settings_resp.get("data", {}).get("settings", []),
                        available_programs=avail_progs if isinstance(avail_progs, list) else None,
                        selected_program=selected_resp.get("data", {}),
                    )
                )
        except AdapterConnectionError as err:
            if time.monotonic() < self._rate_limited_until:
                _LOGGER.warning(
                    "Home Connect rate limit during appliance details fetch (%s). Returning cached state.",
                    err,
                )
                return list(self._last_devices) if self._last_devices else devices
            raise
        self._last_devices = list(devices)
        self._last_full_rest_sync = time.monotonic()
        return devices

    async def async_start_push_listener(
        self,
        callback: Callable[[ApplianceDevice], None],
    ) -> None:
        """Start Home Connect SSE push listener (matches BaseApplianceAdapter interface)."""
        token = self.config.get(CONF_TOKEN)
        if not token:
            return

        async def _on_event(payload: dict[str, Any]) -> None:
            ha_id = str(payload.get("haId") or "")
            items = payload.get("items") or []
            if not ha_id or not isinstance(items, list):
                return
            by_id = {d.native_id: d for d in self._last_devices}
            dev = by_id.get(ha_id)
            if dev is None:
                return
            changed = False
            ev_store = self._active_events.setdefault(ha_id, {})
            dishwasher_event_keys = {
                "Dishcare.Dishwasher.Event.RinseAidLack",
                "Dishcare.Dishwasher.Event.RinseAidNearlyEmpty",
                "Dishcare.Dishwasher.Event.SaltLack",
                "Dishcare.Dishwasher.Event.SaltNearlyEmpty",
                "Dishcare.Dishwasher.Status.RinseAidLack",
                "Dishcare.Dishwasher.Status.SaltLack",
            }
            for item in items:
                key = str(item.get("key") or "")
                val = item.get("value")
                if key == "BSH.Common.Status.OperationState" and val is not None:
                    short = str(val).rsplit(".", 1)[-1].lower()
                    dev.state = _OP_STATE_MAP.get(short, self.normalize_state(short))
                    changed = True
                elif key == "BSH.Common.Root.ActiveProgram" and val:
                    dev.program_name = str(val).rsplit(".", 1)[-1]
                    changed = True
                elif key == "BSH.Common.Status.DoorState" and val is not None:
                    dev.door_open = str(val).endswith("Open")
                    changed = True
                elif key == "BSH.Common.Option.RemainingProgramTime" and isinstance(val, (int, float)):
                    dev.remaining_seconds = int(val)
                    changed = True
                elif key == "BSH.Common.Option.ProgramProgress" and isinstance(val, (int, float)):
                    dev.progress_pct = int(val)
                    changed = True
                elif key == "BSH.Common.Setting.PowerState" and val is not None:
                    short_p = str(val).rsplit(".", 1)[-1].lower()
                    dev.is_on = short_p == "on"
                    if short_p in ("off", "standby") and dev.state in ("idle", "unknown", ""):
                        dev.state = "off"
                    changed = True
                elif key in dishwasher_event_keys and val is not None:
                    ev_store[key] = val
                    status_merged = dict((dev.extra or {}).get("status") or {})
                    status_merged.update(ev_store)
                    settings_cur = dict((dev.extra or {}).get("settings") or {})
                    dev.consumables, dev.alerts = self._extract_consumables_and_alerts(
                        dev.category, status_merged, {}, settings_cur
                    )
                    changed = True
            if changed:
                callback(dev)

        backoff = 10
        while True:
            remaining_rl = max(self._rate_limited_until, self._RATE_LIMIT_UNTIL.get(self.entry_id, 0.0)) - time.monotonic()
            if remaining_rl > 0:
                await asyncio.sleep(min(remaining_rl, 3600))
                continue
            try:
                await self.async_listen_push(_on_event)
            except asyncio.CancelledError:
                return
            except Exception:
                pass
            await asyncio.sleep(backoff)
            backoff = min(600, backoff * 2)

    async def async_listen_push(
        self,
        callback: Callable[[dict[str, Any]], Coroutine[Any, Any, None]],
    ) -> None:
        """Listen to Home Connect Server-Sent Events (SSE) to minimize REST polling."""
        token = self.config.get(CONF_TOKEN)
        if not token:
            return
        url = f"{self._base_url()}/homeappliances/events"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "text/event-stream",
        }
        sse_timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=None)
        try:
            async with self.session.get(url, headers=headers, timeout=sse_timeout) as resp:
                if resp.status == 429:
                    retry_after = 600
                    try:
                        retry_after = max(60, int(resp.headers.get("Retry-After", "600")))
                    except (ValueError, TypeError):
                        pass
                    self._rate_limited_until = time.monotonic() + retry_after
                    self._RATE_LIMIT_UNTIL[self.entry_id] = self._rate_limited_until
                    resume_at = (datetime.now() + timedelta(seconds=retry_after)).strftime("%H:%M:%S")
                    _LOGGER.warning(
                        "Home Connect SSE rate limit (HTTP 429): pause %ds (reprise prévue vers %s)",
                        retry_after,
                        resume_at,
                    )
                    return
                if resp.status == 401:
                    try:
                        await self.async_authenticate()
                    except Exception:
                        pass
                    return
                if resp.status != 200:
                    return
                self._sse_connected = True
                self._last_sse_activity = time.monotonic()
                event_type = ""
                async for raw_line in resp.content:
                    self._last_sse_activity = time.monotonic()
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if line.startswith("event:"):
                        event_type = line[6:].strip().upper()
                    elif line.startswith("data:") and event_type in (
                        "STATUS",
                        "NOTIFY",
                        "EVENT",
                        "CONNECTED",
                        "DISCONNECTED",
                    ):
                        try:
                            payload = json.loads(line[5:].strip())
                            if isinstance(payload, dict):
                                await callback(payload)
                        except ValueError:
                            continue
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
            return
        finally:
            self._sse_connected = False

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        status_items: list[dict[str, Any]] | None = None,
        active_program: dict[str, Any] | None = None,
        settings_items: list[dict[str, Any]] | None = None,
        available_programs: list[dict[str, Any]] | None = None,
        selected_program: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        ha_id = str(raw.get("haId", ""))
        raw_type = str(raw.get("type", ""))
        category = _CATEGORY_MAP.get(
            raw_type.lower(), self.infer_category(raw_type)
        )
        self._device_categories[ha_id] = category
        status_map = {
            item["key"]: item.get("value")
            for item in (status_items or [])
            if "key" in item
        }
        settings_map = {
            item["key"]: item.get("value")
            for item in (settings_items or [])
            if "key" in item
        }
        prog_source = active_program or selected_program or {}
        options_list = prog_source.get("options", [])
        options_map = {
            opt["key"]: opt.get("value")
            for opt in options_list
            if "key" in opt
        }

        op_state_raw = str(
            status_map.get("BSH.Common.Status.OperationState", "")
        ).split(".")[-1].lower()
        state = _OP_STATE_MAP.get(op_state_raw, self.normalize_state(op_state_raw))

        door_raw = str(status_map.get("BSH.Common.Status.DoorState", "")).split(".")[-1].lower()
        door_open: bool | None = None
        if door_raw == "open":
            door_open = True
        elif door_raw in ("closed", "locked"):
            door_open = False

        remote_active = status_map.get("BSH.Common.Status.RemoteControlActive")
        remote_start_allowed = status_map.get(
            "BSH.Common.Status.RemoteControlStartAllowed",
            status_map.get("BSH.Common.Status.RemoteStartAllowance"),
        )
        remote_start_ready: bool | None = None
        if remote_active is not None or remote_start_allowed is not None:
            remote_start_ready = bool(
                (True if remote_active is None else remote_active)
                and (True if remote_start_allowed is None else remote_start_allowed)
            )

        power_raw = str(settings_map.get("BSH.Common.Setting.PowerState", "")).split(".")[-1].lower()
        is_on: bool | None = None
        if power_raw == "on":
            is_on = True
        elif power_raw in ("off", "standby"):
            is_on = False
            if state in ("idle", "unknown", ""):
                state = "off"

        child_lock = settings_map.get("BSH.Common.Setting.ChildLock")
        prog_key = prog_source.get("key")
        program_name = (
            prog_source.get("name")
            or (prog_key.split(".")[-1] if isinstance(prog_key, str) and prog_key else None)
        )

        # Programs discovery & short-name mapping
        supported_programs: list[str] = []
        prog_map: dict[str, str] = {}
        for p in available_programs or []:
            if not isinstance(p, dict) or not p.get("key"):
                continue
            full_k = str(p["key"])
            short_k = str(p.get("name") or full_k.split(".")[-1])
            supported_programs.append(short_k)
            prog_map[short_k] = full_k
            prog_map[full_k] = full_k
        if not supported_programs:
            supported_programs = list(_FALLBACK_PROGRAMS.get(category, []))
        if prog_map:
            self._program_maps[ha_id] = prog_map

        remaining_s = self._as_int(options_map.get("BSH.Common.Option.RemainingProgramTime"))
        elapsed_s = self._as_int(options_map.get("BSH.Common.Option.ElapsedProgramTime"))
        delay_s = self._as_int(options_map.get("BSH.Common.Option.StartInRelative"))
        progress = self._as_int(options_map.get("BSH.Common.Option.ProgramProgress"))

        target_temp, current_temp, spin_speed, dryness_level = self._extract_domain_options(
            category, options_map, status_map, settings_map
        )
        merged_status = {**status_map, **self._active_events.get(ha_id, {})}
        consumables, alerts = self._extract_consumables_and_alerts(
            category, merged_status, options_map, settings_map
        )

        zones: list[dict[str, Any]] = []
        if category == ApplianceCategory.REFRIGERATION:
            for z_label, cur_k, set_k in (
                ("Réfrigérateur", "Refrigeration.FridgeFreezer.Status.CurrentTemperatureRefrigerator", "Refrigeration.Common.Setting.Refrigerator.SetpointTemperature"),
                ("Réfrigérateur (FF)", "Refrigeration.FridgeFreezer.Status.CurrentTemperatureRefrigerator", "Refrigeration.FridgeFreezer.Setting.SetpointTemperatureRefrigerator"),
                ("Congélateur", "Refrigeration.FridgeFreezer.Status.CurrentTemperatureFreezer", "Refrigeration.Common.Setting.Freezer.SetpointTemperature"),
                ("Congélateur (FF)", "Refrigeration.FridgeFreezer.Status.CurrentTemperatureFreezer", "Refrigeration.FridgeFreezer.Setting.SetpointTemperatureFreezer"),
                ("Chiller", "Refrigeration.FridgeFreezer.Status.CurrentTemperatureChiller", "Refrigeration.FridgeFreezer.Setting.SetpointTemperatureChiller"),
                ("Cave Zone 1", "Refrigeration.Common.Status.WineCompartment.CurrentTemperature", "Refrigeration.Common.Setting.WineCompartment.SetpointTemperature"),
                ("Cave Zone 2", "Refrigeration.Common.Status.WineCompartment2.CurrentTemperature", "Refrigeration.Common.Setting.WineCompartment2.SetpointTemperature"),
                ("Cave Zone 3", "Refrigeration.Common.Status.WineCompartment3.CurrentTemperature", "Refrigeration.Common.Setting.WineCompartment3.SetpointTemperature"),
            ):
                cur_v = self._as_float(status_map.get(cur_k))
                tgt_v = self._as_float(settings_map.get(set_k))
                if (cur_v is not None or tgt_v is not None) and not any(z["name"].split(" (")[0] == z_label.split(" (")[0] for z in zones):
                    zones.append({"name": z_label.split(" (")[0], "current_temp": cur_v, "target_temp": tgt_v})

        core_temp = self._as_float(
            status_map.get("Cooking.Oven.Status.MeatProbeTemperature")
            or options_map.get("Cooking.Oven.Option.MeatProbeTemperature")
        )
        battery_pct = self._as_int(status_map.get("BSH.Common.Status.BatteryLevel"))
        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.LAUNDRY:
            supported_options["spin_speed"] = ["RPM400", "RPM800", "RPM1200", "RPM1400", "RPM1600"]
            supported_options["dryness_level"] = ["IronDry", "CupboardDry", "CupboardDryPlus"]
        elif category == ApplianceCategory.DISHWASHER:
            supported_options["vario_speed"] = ["true", "false"]
            supported_options["extra_dry"] = ["true", "false"]
            supported_options["half_load"] = ["true", "false"]
        elif category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["true", "false"]
            supported_options["super_cool"] = ["true", "false"]
            supported_options["super_freeze"] = ["true", "false"]
        elif category == ApplianceCategory.ROBOT_VACUUM:
            supported_options["suction"] = ["Quiet", "Auto", "Turbo"]

        connection_mode = (
            "local"
            if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST)
            else "cloud_ws"
        )
        return ApplianceDevice(
            uid=self.make_uid(ha_id),
            entry_id=self.entry_id,
            native_id=ha_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("vib") or raw.get("enumber") or raw_type),
            name=str(raw.get("name") or raw_type or ha_id),
            category=category,
            connection_mode=connection_mode,
            online=bool(raw.get("connected", True)),
            state=state if raw.get("connected", True) else "offline",
            program_name=program_name,
            progress_pct=progress,
            remaining_seconds=remaining_s,
            elapsed_seconds=elapsed_s,
            delay_start_seconds=delay_s,
            target_temp=target_temp,
            current_temp=current_temp,
            spin_speed=spin_speed,
            dryness_level=dryness_level,
            supports_power="BSH.Common.Setting.PowerState" in settings_map,
            is_on=is_on,
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start="BSH.Common.Option.StartInRelative" in options_map
            or category in (ApplianceCategory.LAUNDRY, ApplianceCategory.DISHWASHER),
            remote_start_ready=remote_start_ready,
            child_lock=bool(child_lock) if child_lock is not None else None,
            door_open=door_open,
            supported_programs=supported_programs,
            supported_options=supported_options,
            consumables=consumables,
            alerts=alerts,
            extra={
                "brand_oem": raw.get("brand"),
                "ws_endpoint": WS_ENDPOINT,
                "zones": zones,
                "core_temp": core_temp,
                "battery": battery_pct,
                "battery_pct": battery_pct,
                "lighting": settings_map.get("BSH.Common.Setting.Lighting"),
                "status": status_map,
                "settings": settings_map,
            },
        )

    @staticmethod
    def _as_int(val: Any) -> int | None:
        if val is None:
            return None
        try:
            return int(val)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _as_float(val: Any) -> float | None:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    def _extract_domain_options(
        self,
        category: ApplianceCategory,
        options: dict[str, Any],
        status: dict[str, Any],
        settings: dict[str, Any],
    ) -> tuple[float | None, float | None, str | None, str | None]:
        target_temp: float | None = None
        current_temp: float | None = None
        spin_speed: str | None = None
        dryness_level: str | None = None

        if category == ApplianceCategory.LAUNDRY:
            raw_temp = options.get("LaundryCare.Washer.Option.Temperature")
            if isinstance(raw_temp, (int, float)):
                target_temp = float(raw_temp)
            elif isinstance(raw_temp, str):
                digits = "".join(c for c in raw_temp.split(".")[-1] if c.isdigit())
                if digits:
                    target_temp = float(digits)
            raw_spin = options.get("LaundryCare.Washer.Option.SpinSpeed")
            if raw_spin is not None:
                spin_speed = str(raw_spin).split(".")[-1]
            raw_dry = options.get("LaundryCare.Dryer.Option.DryingTarget")
            if raw_dry is not None:
                dryness_level = str(raw_dry).split(".")[-1]
        elif category == ApplianceCategory.COOKING:
            target_temp = self._as_float(
                options.get("Cooking.Oven.Option.SetpointTemperature")
            )
            current_temp = self._as_float(
                status.get("Cooking.Oven.Status.CurrentCavityTemperature")
            )
        elif category == ApplianceCategory.REFRIGERATION:
            target_temp = self._as_float(
                settings.get("Refrigeration.FridgeFreezer.Setting.SetpointTemperatureRefrigerator")
                or settings.get("Refrigeration.Common.Setting.Refrigerator.SetpointTemperature")
                or settings.get("Refrigeration.Common.Setting.WineCompartment.SetpointTemperature")
            )
            current_temp = self._as_float(
                status.get("Refrigeration.FridgeFreezer.Status.CurrentTemperatureRefrigerator")
                or status.get("Refrigeration.Common.Status.WineCompartment.CurrentTemperature")
            )
        elif category == ApplianceCategory.AIR_TREATMENT:
            target_temp = self._as_float(
                options.get("HeatingVentilationAirConditioning.AirConditioner.Option.SetpointTemperature")
            )
        return target_temp, current_temp, spin_speed, dryness_level

    @staticmethod
    def _is_event_present(val: Any) -> bool:
        if val is True:
            return True
        if isinstance(val, str):
            return val.rsplit(".", 1)[-1].lower() == "present"
        return False

    def _extract_consumables_and_alerts(
        self,
        category: ApplianceCategory,
        status: dict[str, Any],
        options: dict[str, Any],
        settings: dict[str, Any],
    ) -> tuple[list[ConsumableItem], list[ApplianceAlert]]:
        consumables: list[ConsumableItem] = []
        alerts: list[ApplianceAlert] = []

        if category == ApplianceCategory.LAUNDRY:
            for idx in ("1", "2"):
                level = status.get(f"LaundryCare.Washer.Status.IDos{idx}Level")
                if level is not None:
                    consumables.append(
                        self.build_consumable(f"idos_{idx}", f"i-Dos {idx}", int(level))
                    )
        elif category == ApplianceCategory.DISHWASHER:
            rinse_lack = self._is_event_present(
                status.get("Dishcare.Dishwasher.Event.RinseAidLack")
            ) or self._is_event_present(
                status.get("Dishcare.Dishwasher.Status.RinseAidLack")
            )
            rinse_low = self._is_event_present(
                status.get("Dishcare.Dishwasher.Event.RinseAidNearlyEmpty")
            )
            if rinse_lack:
                consumables.append(self.build_consumable("rinse_aid", "Liquide de rinçage", 0))
                alerts.append(self.build_alert("rinse_aid_lack", "warning", "Liquide de rinçage manquant"))
            elif rinse_low:
                consumables.append(self.build_consumable("rinse_aid", "Liquide de rinçage", 10))
                alerts.append(self.build_alert("rinse_aid_low", "warning", "Liquide de rinçage presque vide"))

            salt_lack = self._is_event_present(
                status.get("Dishcare.Dishwasher.Event.SaltLack")
            ) or self._is_event_present(
                status.get("Dishcare.Dishwasher.Status.SaltLack")
            )
            salt_low = self._is_event_present(
                status.get("Dishcare.Dishwasher.Event.SaltNearlyEmpty")
            )
            if salt_lack:
                consumables.append(self.build_consumable("salt", "Sel régénérant", 0))
                alerts.append(self.build_alert("salt_lack", "warning", "Sel régénérant manquant"))
            elif salt_low:
                consumables.append(self.build_consumable("salt", "Sel régénérant", 10))
                alerts.append(self.build_alert("salt_low", "warning", "Sel régénérant presque vide"))
        elif category == ApplianceCategory.COFFEE:
            if status.get("ConsumerProducts.CoffeeMaker.Status.WaterTankEmpty") is True:
                alerts.append(self.build_alert("water_tank_empty", "warning", "Réservoir d'eau vide"))
            if status.get("ConsumerProducts.CoffeeMaker.Status.BeanContainerEmpty") is True:
                alerts.append(self.build_alert("bean_empty", "warning", "Bac à grains vide"))
            if status.get("ConsumerProducts.CoffeeMaker.Status.DripTrayFull") is True:
                alerts.append(self.build_alert("drip_tray_full", "warning", "Bac d'égouttage plein"))
        elif category == ApplianceCategory.REFRIGERATION:
            wf = settings.get("Refrigeration.Common.Setting.WaterFilterUsageTime")
            if wf is not None:
                consumables.append(self.build_consumable("water_filter", "Filtre à eau", int(wf), resettable=True))

        return consumables, alerts

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        prog_map = self._program_maps.get(appliance_id, {})
        cat = self._device_categories.get(appliance_id)

        if command == CMD_START:
            if "program" in params:
                resolved = prog_map.get(str(params["program"]), params["program"])
                await self._request(
                    "PUT",
                    f"/homeappliances/{appliance_id}/programs/active",
                    json_body={"data": {"key": resolved, "options": params.get("options", [])}},
                )
            else:
                await self._request(
                    "PUT",
                    f"/homeappliances/{appliance_id}/commands/BSH.Common.Command.ResumeProgram",
                    json_body={"data": {"key": "BSH.Common.Command.ResumeProgram", "value": True}},
                )
        elif command == CMD_PAUSE:
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/commands/BSH.Common.Command.PauseProgram",
                json_body={"data": {"key": "BSH.Common.Command.PauseProgram", "value": True}},
            )
        elif command == CMD_STOP:
            await self._request(
                "DELETE",
                f"/homeappliances/{appliance_id}/programs/active",
            )
        elif command == CMD_DOCK_RETURN:
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active",
                json_body={"data": {"key": "ConsumerProducts.CleaningRobot.Program.Basic.Docking"}},
            )
        elif command in (CMD_POWER_ON, CMD_POWER_OFF):
            state_val = (
                "BSH.Common.EnumType.PowerState.On"
                if command == CMD_POWER_ON
                else "BSH.Common.EnumType.PowerState.Off"
            )
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/settings/BSH.Common.Setting.PowerState",
                json_body={"data": {"key": "BSH.Common.Setting.PowerState", "value": state_val}},
            )
        elif command == CMD_SET_PROGRAM:
            prog_key = params.get("program")
            if not prog_key:
                raise ValueError("Missing 'program' parameter")
            resolved = prog_map.get(str(prog_key), prog_key)
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active",
                json_body={"data": {"key": resolved, "options": params.get("options", [])}},
            )
        elif command == CMD_SET_TEMPERATURE:
            default_key = (
                "Refrigeration.FridgeFreezer.Setting.SetpointTemperatureRefrigerator"
                if cat == ApplianceCategory.REFRIGERATION
                else (
                    "HeatingVentilationAirConditioning.AirConditioner.Option.SetpointTemperature"
                    if cat == ApplianceCategory.AIR_TREATMENT
                    else "Cooking.Oven.Option.SetpointTemperature"
                )
            )
            key = params.get("key", default_key)
            endpoint = (
                f"/homeappliances/{appliance_id}/settings/{key}"
                if ".Setting." in key
                else f"/homeappliances/{appliance_id}/programs/active/options/{key}"
            )
            await self._request(
                "PUT",
                endpoint,
                json_body={"data": {"key": key, "value": params.get("temperature")}},
            )
        elif command == CMD_SET_DELAY_START:
            secs = (
                int(params["seconds"])
                if "seconds" in params
                else int(params.get("minutes", 0)) * 60
            )
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active/options/BSH.Common.Option.StartInRelative",
                json_body={
                    "data": {
                        "key": "BSH.Common.Option.StartInRelative",
                        "value": secs,
                    }
                },
            )
        elif command == CMD_SET_CHILD_LOCK:
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/settings/BSH.Common.Setting.ChildLock",
                json_body={
                    "data": {
                        "key": "BSH.Common.Setting.ChildLock",
                        "value": bool(params.get("enabled", True)),
                    }
                },
            )
        elif command == CMD_SET_OPTION:
            raw_opt = params.get("key") or params.get("option")
            if not raw_opt:
                raise ValueError("Missing 'key' or 'option' parameter")
            key = _OPTION_KEY_MAP.get(str(raw_opt), str(raw_opt))
            val = params.get("value")
            if isinstance(val, str) and val.lower() in ("true", "false"):
                val = val.lower() == "true"
            endpoint = (
                f"/homeappliances/{appliance_id}/settings/{key}"
                if ".Setting." in key
                else f"/homeappliances/{appliance_id}/programs/active/options/{key}"
            )
            await self._request(
                "PUT",
                endpoint,
                json_body={"data": {"key": key, "value": val}},
            )
        else:
            raise ValueError(f"Unsupported Home Connect command: {command}")
