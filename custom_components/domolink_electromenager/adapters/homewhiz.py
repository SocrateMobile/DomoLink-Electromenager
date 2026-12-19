"""HomeWhiz (Beko / Grundig / Arcelik) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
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
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

ARCELIK_API_BASE = "https://api.arcelikiot.com"
ARCELIK_ENERGY_BASE = "https://energymanagementapi.arcelikiot.com"

_HOMEWHIZ_TYPE_MAP: dict[str, ApplianceCategory] = {
    "WASHER": ApplianceCategory.LAUNDRY,
    "DRYER": ApplianceCategory.LAUNDRY,
    "WASHING_MACHINE": ApplianceCategory.LAUNDRY,
    "WASHER_DRYER": ApplianceCategory.LAUNDRY,
    "DISHWASHER": ApplianceCategory.DISHWASHER,
    "OVEN": ApplianceCategory.COOKING,
    "REFRIGERATOR": ApplianceCategory.REFRIGERATION,
    "FRIDGE": ApplianceCategory.REFRIGERATION,
    "AC": ApplianceCategory.AIR_TREATMENT,
    "AIR_CONDITIONER": ApplianceCategory.AIR_TREATMENT,
}

_STATE_BYTE_MAP: dict[int, str] = {
    10: "idle",
    20: "running",
    30: "paused",
    40: "delayed",
    50: "finished",
    60: "error",
}

_ARCELIK_PROGRAMS: dict[ApplianceCategory, dict[int, str]] = {
    ApplianceCategory.LAUNDRY: {
        1: "Cottons",
        2: "Cottons Eco",
        3: "Anti Allergy",
        4: "Synthetics",
        5: "Steam Refresh",
        6: "WoolProtect",
        7: "Bedding",
        8: "Spin+Pump",
        9: "MultiSense",
        10: "StainCare",
        11: "Shirts",
        12: "Express",
    },
    ApplianceCategory.DISHWASHER: {
        0: "Eco 50",
        1: "Auto 40-65",
        2: "Prewash",
        3: "Mini 30",
        4: "GlassCare",
        5: "QuickWash 58",
        6: "Intensive 70",
        7: "HygieneCare",
        8: "All-in-Wash",
        9: "SilentWash",
    },
    ApplianceCategory.COOKING: {
        0: "Static",
        1: "Static+Fan",
        2: "Fan Heating",
        3: "Multi Cooking",
        4: "Fan+Bottom",
        5: "Eco Grill",
        6: "Full Grill",
        8: "Full Grill+Fan",
        10: "Bottom Heating",
        13: "Warm Keeping",
        16: "Eco Fan Heating",
        18: "Low Temp Cooking",
    },
    ApplianceCategory.REFRIGERATION: {0: "Celsius", 1: "Fahrenheit"},
    ApplianceCategory.AIR_TREATMENT: {0: "Auto", 1: "Cool", 2: "Dry", 3: "Fan", 4: "Heat"},
}


class HomeWhizAdapter(BaseApplianceAdapter):
    """Adapter for Beko / Grundig HomeWhiz cloud & local BLE/Wi-Fi."""

    brand_key = "homewhiz"
    display_name = "HomeWhiz"
    supports_local = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._device_categories: dict[str, ApplianceCategory] = {}

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"http://{host}"
            return host
        return ARCELIK_API_BASE

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.get(CONF_TOKEN, '')}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        allow_404: bool = False,
    ) -> dict[str, Any]:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else f"{self._base_url()}{path_or_url}"
        )
        try:
            async with self.session.request(
                method,
                url,
                json=json_body,
                headers=headers if headers is not None else self._headers(),
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(f"HomeWhiz authentication failed (HTTP {resp.status})")
                if allow_404 and resp.status == 404:
                    return {}
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(f"HomeWhiz API error {resp.status}: {text[:200]}")
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"data": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"HomeWhiz connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if username and password and not self.config.get(CONF_TOKEN):
            resp = await self._request(
                "POST",
                f"{ARCELIK_API_BASE}/auth/login",
                json_body={"username": username, "password": password},
                headers={"Content-Type": "application/json"},
            )
            token = resp.get("data", {}).get("credentials", {}).get("accessToken") or resp.get("accessToken")
            if not token:
                raise AdapterAuthError("HomeWhiz login returned no accessToken")
            self.config[CONF_TOKEN] = token
            return {CONF_TOKEN: token}
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing HomeWhiz credentials or token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/api/v1/appliances")
        raw_list = resp.get("data", [])
        devices: list[ApplianceDevice] = []
        for raw in raw_list:
            app_id = str(raw.get("applianceId") or raw.get("id") or "")
            if not app_id:
                continue
            status_resp = await self._request(
                "GET", f"/api/v1/appliances/{app_id}/status", allow_404=True
            )
            energy_resp = await self._request(
                "GET",
                f"{ARCELIK_ENERGY_BASE}/api/v1/appliances/{app_id}/energy",
                allow_404=True,
            )
            devices.append(
                self.normalize_appliance(
                    raw,
                    status_data=status_resp.get("data", status_resp),
                    energy_data=energy_resp.get("data", energy_resp),
                )
            )
        return devices

    @staticmethod
    def decode_wifi_array(
        byte_array: list[int],
        index_map: dict[str, int] | None = None,
    ) -> dict[str, int]:
        """Decode HomeWhiz byte-array telemetry using wifiArrayIndex offsets."""
        default_map = {
            "state": 35,
            "program": 36,
            "temperature": 37,
            "spin": 38,
            "remaining_hours": 39,
            "remaining_minutes": 40,
            "autodose_detergent": 45,
            "autodose_softener": 46,
            "child_lock": 48,
            "door_open": 49,
        }
        mapping = {**default_map, **(index_map or {})}
        decoded: dict[str, int] = {}
        for key, idx in mapping.items():
            if 0 <= idx < len(byte_array):
                decoded[key] = int(byte_array[idx])
        return decoded

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        status_data: dict[str, Any] | None = None,
        energy_data: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        app_id = str(raw.get("applianceId") or raw.get("id") or "")
        raw_type = str(raw.get("applianceType") or raw.get("type") or "").upper()
        category = _HOMEWHIZ_TYPE_MAP.get(raw_type, self.infer_category(raw_type))
        self._device_categories[app_id] = category

        status = status_data or {}
        byte_array = status.get("wfa") or status.get("wifiArray") or []
        index_map = raw.get("wifiArrayIndex") or status.get("wifiArrayIndex")
        if not index_map and byte_array:
            if category == ApplianceCategory.DISHWASHER:
                index_map = {"program": 37, "tablet": 38, "fastwash": 39, "extra_shiny": 40, "strong_wash": 41}
            elif category == ApplianceCategory.COOKING:
                index_map = {"temperature": 35, "program": 40, "booster": 43}
            elif category == ApplianceCategory.REFRIGERATION:
                index_map = {"cooler_temp": 35, "freezer_temp": 36, "quick_cool": 40, "quick_freeze": 41, "ice_machine": 45, "vacation_mode": 51, "eco_fuzzy": 52}
        decoded = self.decode_wifi_array(byte_array, index_map) if byte_array else {}

        raw_state = decoded.get("state")
        if raw_state is not None:
            state = _STATE_BYTE_MAP.get(raw_state, "idle")
        else:
            state = self.normalize_state(status.get("state"))

        online = bool(status.get("connected", raw.get("connected", True)))
        if not online:
            state = "offline"

        rem_h = decoded.get("remaining_hours")
        rem_m = decoded.get("remaining_minutes")
        remaining_seconds = (
            (rem_h * 3600 + rem_m * 60)
            if rem_h is not None and rem_m is not None
            else None
        )

        consumables: list[ConsumableItem] = []
        det_lvl = decoded.get("autodose_detergent", status.get("autoDoseDetergent"))
        if det_lvl is not None:
            consumables.append(
                self.build_consumable("autodose_detergent", "AutoDose Lessive", int(det_lvl))
            )
        soft_lvl = decoded.get("autodose_softener", status.get("autoDoseSoftener"))
        if soft_lvl is not None:
            consumables.append(
                self.build_consumable("autodose_softener", "AutoDose Adoucissant", int(soft_lvl))
            )

        prog_table = _ARCELIK_PROGRAMS.get(category, {})
        prog_code = decoded.get("program")
        prog_name = prog_table.get(prog_code, str(prog_code)) if prog_code is not None else status.get("program")
        remote_start_ready = bool(byte_array[32] == 170) if len(byte_array) > 32 and byte_array[32] else None

        zones: list[dict[str, Any]] = []
        if category == ApplianceCategory.REFRIGERATION:
            if "cooler_temp" in decoded:
                zones.append({"name": "Réfrigérateur", "target_temp": float(decoded["cooler_temp"])})
            if "freezer_temp" in decoded:
                zones.append({"name": "Congélateur", "target_temp": -float(abs(decoded["freezer_temp"]))})

        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.LAUNDRY:
            supported_options["prewash"] = ["true", "false"]
            supported_options["anti_crease"] = ["true", "false"]
        elif category == ApplianceCategory.DISHWASHER:
            supported_options["fastwash"] = ["true", "false"]
            supported_options["extra_shiny"] = ["true", "false"]
            supported_options["strong_wash"] = ["true", "false"]
        elif category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["true", "false"]
            supported_options["quick_cool"] = ["true", "false"]
            supported_options["quick_freeze"] = ["true", "false"]
        elif category == ApplianceCategory.COOKING:
            supported_options["booster"] = ["true", "false"]

        energy = energy_data or {}
        energy_cycle = energy.get("cycleKwh") or energy.get("energyKwhCycle")
        energy_total = energy.get("totalKwh") or energy.get("energyKwhTotal")
        power_w = energy.get("powerW") or energy.get("currentPowerW")
        target_temp = (
            float(decoded["cooler_temp"])
            if category == ApplianceCategory.REFRIGERATION and "cooler_temp" in decoded
            else (float(decoded["temperature"]) if "temperature" in decoded else None)
        )

        return ApplianceDevice(
            uid=self.make_uid(app_id),
            entry_id=self.entry_id,
            native_id=app_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("model") or raw.get("brand") or raw_type),
            name=str(raw.get("name") or raw_type or app_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=online,
            state=state,
            program_name=prog_name,
            remaining_seconds=remaining_seconds,
            target_temp=target_temp,
            spin_speed=f"{decoded['spin'] * 100} rpm" if decoded.get("spin") else None,
            supports_power=True,
            is_on=state != "idle",
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start=category in (ApplianceCategory.LAUNDRY, ApplianceCategory.DISHWASHER),
            remote_start_ready=remote_start_ready,
            child_lock=bool(decoded["child_lock"]) if "child_lock" in decoded else None,
            door_open=bool(decoded["door_open"]) if "door_open" in decoded else None,
            supported_programs=list(prog_table.values()),
            supported_options=supported_options,
            power_w=float(power_w) if power_w is not None else None,
            energy_kwh_cycle=float(energy_cycle) if energy_cycle is not None else None,
            energy_kwh_total=float(energy_total) if energy_total is not None else None,
            consumables=consumables,
            extra={
                "appliance_type": raw_type,
                "zones": zones,
                "wifi_array_decoded": decoded,
                "energy": energy,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        cat = self._device_categories.get(appliance_id, ApplianceCategory.LAUNDRY)
        if command == CMD_START:
            payload = {"index": 35, "value": 20}
        elif command == CMD_PAUSE:
            payload = {"index": 35, "value": 30}
        elif command == CMD_STOP:
            payload = {"index": 35, "value": 10}
        elif command == CMD_POWER_ON:
            payload = {"index": 35, "value": 10}
        elif command == CMD_POWER_OFF:
            payload = {"index": 35, "value": 0}
        elif command == CMD_SET_PROGRAM:
            raw_prog = params.get("program", 1)
            rev_map = {v.lower(): k for k, v in _ARCELIK_PROGRAMS.get(cat, {}).items()}
            prog_val = rev_map.get(str(raw_prog).lower(), int(raw_prog) if str(raw_prog).isdigit() else 1)
            prog_idx = 37 if cat == ApplianceCategory.DISHWASHER else (40 if cat == ApplianceCategory.COOKING else 36)
            payload = {"index": prog_idx, "value": prog_val}
        elif command == CMD_SET_TEMPERATURE:
            idx = 35 if cat in (ApplianceCategory.COOKING, ApplianceCategory.REFRIGERATION) else 37
            payload = {"index": idx, "value": int(params.get("temperature", 40))}
        elif command == CMD_SET_DELAY_START:
            mins = int(params["seconds"]) // 60 if "seconds" in params else int(params.get("minutes", 0))
            payload = {"index": 41, "value": mins}
        elif command == CMD_SET_CHILD_LOCK:
            payload = {"index": 48, "value": 1 if params.get("enabled", True) else 0}
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = params.get("value")
            is_true = 1 if (str(val).lower() in ("true", "1", "on") or val is True) else 0
            opt_idx = {
                "prewash": 40,
                "anti_crease": 66,
                "fastwash": 39,
                "extra_shiny": 40,
                "strong_wash": 41,
                "quick_cool": 40,
                "quick_freeze": 41,
                "holiday": 51,
                "booster": 43,
            }
            if opt not in opt_idx:
                raise ValueError(f"Unsupported HomeWhiz option: {opt}")
            payload = {"index": opt_idx[opt], "value": is_true}
        else:
            raise ValueError(f"Unsupported HomeWhiz command: {command}")

        await self._request(
            "POST",
            f"/api/v1/appliances/{appliance_id}/command",
            json_body=payload,
        )
