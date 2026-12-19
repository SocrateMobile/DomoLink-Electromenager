"""LG ThinQ (v1/v2 REST + mTLS profile) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_RETURN,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SET_CHILD_LOCK,
    CMD_SET_DELAY_START,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
    CONF_API_KEY,
    CONF_HOST,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

THINQ_KIC_BASE = "https://kic-service.lgthinq.com:46030/v1"

_THINQ_TYPE_MAP: dict[str, ApplianceCategory] = {
    "LAUNDRY": ApplianceCategory.LAUNDRY,
    "WASHER": ApplianceCategory.LAUNDRY,
    "DRYER": ApplianceCategory.LAUNDRY,
    "WASHTOWER": ApplianceCategory.LAUNDRY,
    "STYLER": ApplianceCategory.LAUNDRY,
    "SHOECARE": ApplianceCategory.LAUNDRY,
    "SHOEDRESSER": ApplianceCategory.LAUNDRY,
    "REFRIGERATOR": ApplianceCategory.REFRIGERATION,
    "WINE_CELLAR": ApplianceCategory.REFRIGERATION,
    "DISHWASHER": ApplianceCategory.DISHWASHER,
    "OVEN": ApplianceCategory.COOKING,
    "COOKTOP": ApplianceCategory.COOKING,
    "HOOD": ApplianceCategory.COOKING,
    "MICROWAVE": ApplianceCategory.COOKING,
    "AIRCON": ApplianceCategory.AIR_TREATMENT,
    "AIR_PURIFIER": ApplianceCategory.AIR_TREATMENT,
    "DEHUMIDIFIER": ApplianceCategory.AIR_TREATMENT,
    "ROBOT_KING": ApplianceCategory.ROBOT_VACUUM,
    "ROBOT_CLEANER": ApplianceCategory.ROBOT_VACUUM,
    "WATER_PURIFIER": ApplianceCategory.OTHER,
    "PLANT_CULTIVATOR": ApplianceCategory.OTHER,
}

_THINQ_FALLBACK_PROGRAMS: dict[ApplianceCategory, list[str]] = {
    ApplianceCategory.LAUNDRY: ["Cotton", "AI Wash", "TurboWash 39", "Eco 40-60", "Delicates", "Quick 14"],
    ApplianceCategory.DISHWASHER: ["Auto", "Eco", "Intensive", "Turbo", "Delicate", "Express"],
    ApplianceCategory.COOKING: ["Convection Bake", "Grill", "Air Fry", "Steam", "Keep Warm"],
    ApplianceCategory.AIR_TREATMENT: ["Auto", "Cool", "Dry", "Fan", "Clean"],
    ApplianceCategory.ROBOT_VACUUM: ["Auto", "Spot", "Zigzag", "Turbo"],
}


class LgThinqAdapter(BaseApplianceAdapter):
    """Adapter for LG ThinQ cloud (kic-service.lgthinq.com:46030/v1/) & local ThinQ."""

    brand_key = "lg_thinq"
    display_name = "LG ThinQ"
    supports_local = True

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return f"{host}/v1"
        return THINQ_KIC_BASE

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.get(CONF_TOKEN, '')}",
            "x-api-key": str(self.config.get(CONF_API_KEY, "VGhpblEyLjAgU0VSVklDRQ==")),
            "x-country": str(self.config.get("country", "FR")),
            "x-language": str(self.config.get("language", "fr-FR")),
            "x-client-id": str(self.config.get("client_id", "domolink-thinq")),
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
                    raise AdapterAuthError(
                        f"LG ThinQ authentication failed (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"LG ThinQ API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"result": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"LG ThinQ connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        if refresh_token:
            resp = await self._request(
                "POST",
                "/emp/oauth2/token",
                json_body={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
            token = resp.get("access_token") or resp.get("result", {}).get("access_token")
            if not token:
                raise AdapterAuthError("LG ThinQ token refresh returned no access_token")
            self.config[CONF_TOKEN] = token
            return {
                CONF_TOKEN: token,
                CONF_REFRESH_TOKEN: resp.get("refresh_token", refresh_token),
            }
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing LG ThinQ OAuth token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/service/application/dashboard")
        raw_list = resp.get("result", {}).get("item", [])
        devices: list[ApplianceDevice] = []
        for raw in raw_list:
            dev_id = str(raw.get("deviceId", ""))
            if not dev_id:
                continue
            profile_url = raw.get("modelJsonUri")
            profile: dict[str, Any] | None = None
            if isinstance(profile_url, str) and profile_url.startswith("http"):
                profile = await self._request("GET", profile_url)
            devices.append(self.normalize_appliance(raw, profile=profile))
        return devices

    @staticmethod
    def parse_profile(profile: dict[str, Any] | None) -> dict[str, Any]:
        """Parse ThinQ mTLS / modelJsonUri profile descriptors."""
        if not profile:
            return {}
        value_section = profile.get("Value", {})
        parsed: dict[str, Any] = {}
        for key, desc in value_section.items():
            if not isinstance(desc, dict):
                continue
            if desc.get("type") == "Enum" and isinstance(desc.get("option"), dict):
                parsed[key] = desc["option"]
            elif desc.get("type") == "Range":
                parsed[key] = {"min": desc.get("min"), "max": desc.get("max")}
        return parsed

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        profile: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        dev_id = str(raw.get("deviceId", ""))
        dev_type = str(raw.get("deviceType") or "").upper()
        category = _THINQ_TYPE_MAP.get(dev_type, self.infer_category(dev_type))

        snapshot = raw.get("snapshot", {})
        # ThinQ v2 nests under washerDryer, dishwasher, refState, airState, ovenState, etc.
        domain_state = (
            snapshot.get("washerDryer")
            or snapshot.get("dishwasher")
            or snapshot.get("refState")
            or snapshot.get("airState")
            or snapshot.get("ovenState")
            or snapshot.get("styler")
            or snapshot.get("robotCleaner")
            or snapshot.get("dehumidifier")
            or snapshot.get("wineCellar")
            or snapshot
        )

        raw_state = str(
            domain_state.get("state")
            or domain_state.get("operationMode")
            or "POWER_OFF"
        ).lower()
        state_map = {
            "power_off": "idle",
            "initial": "idle",
            "standby": "idle",
            "running": "running",
            "cleaning": "running",
            "rinse_hold": "paused",
            "pause": "paused",
            "reserved": "delayed",
            "end": "finished",
            "complete": "finished",
            "charging": "charging",
            "homing": "docked",
            "error": "error",
        }
        state = state_map.get(raw_state, self.normalize_state(raw_state))
        online = bool(snapshot.get("online", raw.get("online", True)))
        if not online:
            state = "offline"

        rem_h = domain_state.get("remainTimeHour")
        rem_m = domain_state.get("remainTimeMinute")
        remaining_seconds = (
            int(rem_h) * 3600 + int(rem_m) * 60
            if rem_h is not None and rem_m is not None
            else None
        )
        init_h = domain_state.get("initialTimeHour")
        init_m = domain_state.get("initialTimeMinute")
        initial_seconds = (
            int(init_h) * 3600 + int(init_m) * 60
            if init_h is not None and init_m is not None
            else None
        )
        elapsed_seconds: int | None = None
        progress_pct: int | None = None
        if initial_seconds and remaining_seconds is not None and initial_seconds >= remaining_seconds:
            elapsed_seconds = initial_seconds - remaining_seconds
            progress_pct = max(0, min(100, int((elapsed_seconds / initial_seconds) * 100)))

        res_h = domain_state.get("reserveTimeHour")
        res_m = domain_state.get("reserveTimeMinute")
        delay_seconds = (
            int(res_h) * 3600 + int(res_m) * 60
            if res_h is not None and res_m is not None
            else None
        )

        target_temp = (
            domain_state.get("targetTemperature")
            or domain_state.get("fridgeTemp")
            or domain_state.get("tempControl")
        )
        current_temp = domain_state.get("currentTemperature") or domain_state.get("tempUnit")

        parsed_profile = self.parse_profile(profile)
        supported_programs: list[str] = []
        for c_key in ("Course", "course", "smartCourse", "SmartCourse"):
            if isinstance(parsed_profile.get(c_key), dict):
                supported_programs = [str(v) for v in parsed_profile[c_key].values()]
                break
        if not supported_programs:
            supported_programs = list(_THINQ_FALLBACK_PROGRAMS.get(category, []))

        supported_options: dict[str, list[str]] = {}
        for p_key, opt_name in (
            ("Spin", "spin_speed"),
            ("spin", "spin_speed"),
            ("DryLevel", "dryness_level"),
            ("dryLevel", "dryness_level"),
            ("Rinse", "rinse"),
            ("WindStrength", "wind_strength"),
        ):
            if isinstance(parsed_profile.get(p_key), dict):
                supported_options[opt_name] = [str(v) for v in parsed_profile[p_key].values()]
        if category == ApplianceCategory.REFRIGERATION:
            supported_options.setdefault("express_fridge", ["true", "false"])
            supported_options.setdefault("express_freeze", ["true", "false"])
            supported_options.setdefault("holiday", ["true", "false"])

        zones: list[dict[str, Any]] = []
        if category == ApplianceCategory.REFRIGERATION:
            for z_label, z_key in (
                ("Réfrigérateur", "fridgeTemp"),
                ("Congélateur", "freezerTemp"),
                ("Zone convertible", "convertibleTemp"),
                ("Supérieur", "upperTemp"),
                ("Milieu", "middleTemp"),
                ("Inférieur", "lowerTemp"),
            ):
                if domain_state.get(z_key) is not None:
                    zones.append({"name": z_label, "target_temp": self._as_float(domain_state[z_key])})

        aq_block = domain_state.get("airState.quality") or domain_state.get("quality") or {}
        pm25 = aq_block.get("PM2") or domain_state.get("PM2")
        humidity = domain_state.get("humidity") or (
            domain_state.get("airState.humidity", {}).get("current")
            if isinstance(domain_state.get("airState.humidity"), dict)
            else None
        )
        air_quality: dict[str, Any] | None = None
        if isinstance(aq_block, dict) and aq_block:
            air_quality = {
                "aqi": aq_block.get("overall"),
                "pm1": aq_block.get("PM1"),
                "pm25": pm25,
                "pm10": aq_block.get("PM10"),
                "odor": aq_block.get("odor"),
                "humidity": humidity,
            }

        wind_str = domain_state.get("windStrength")
        speed_pct = {"LOW": 30, "MID": 60, "HIGH": 90, "POWER": 100, "AUTO": 50}.get(str(wind_str).upper()) if wind_str else None
        power_w = self._as_float(domain_state.get("currentPower") or domain_state.get("onCurrent"))
        battery_pct = domain_state.get("batteryLevel") or domain_state.get("battery")

        consumables: list[ConsumableItem] = []
        if domain_state.get("waterFilter") is not None:
            consumables.append(self.build_consumable("water_filter", "Filtre à eau", int(domain_state["waterFilter"]), True))
        if domain_state.get("freshAirFilter") is not None:
            consumables.append(self.build_consumable("air_filter", "Filtre à air frais", int(domain_state["freshAirFilter"]), True))
        if domain_state.get("filterInfo") is not None:
            consumables.append(self.build_consumable("filter", "Filtre purificateur", int(domain_state["filterInfo"]), True))

        alerts: list[ApplianceAlert] = []
        if domain_state.get("rinseRefill"):
            alerts.append(self.build_alert("rinse_refill", "warning", "Liquide de rinçage bas"))
        if domain_state.get("saltRefill"):
            alerts.append(self.build_alert("salt_refill", "warning", "Sel régénérant bas"))
        if domain_state.get("atLeastOneDoorOpen") in ("OPEN", True):
            alerts.append(self.build_alert("door_open", "warning", "Porte ouverte"))

        return ApplianceDevice(
            uid=self.make_uid(dev_id),
            entry_id=self.entry_id,
            native_id=dev_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("modelName") or dev_type or dev_id),
            name=str(raw.get("alias") or raw.get("modelName") or dev_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=online,
            state=state,
            program_name=domain_state.get("course") or domain_state.get("currentCourse"),
            program_phase=domain_state.get("processState") or domain_state.get("preState"),
            progress_pct=progress_pct,
            remaining_seconds=remaining_seconds,
            elapsed_seconds=elapsed_seconds,
            delay_start_seconds=delay_seconds,
            target_temp=self._as_float(target_temp),
            current_temp=self._as_float(current_temp),
            spin_speed=str(domain_state["spin"]) if domain_state.get("spin") else None,
            dryness_level=str(domain_state["dryLevel"]) if domain_state.get("dryLevel") else None,
            supports_power=True,
            is_on=raw_state != "power_off",
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start=category in (ApplianceCategory.LAUNDRY, ApplianceCategory.DISHWASHER),
            remote_start_ready=domain_state.get("remoteStart") in ("REMOTE_START_ON", True),
            child_lock=domain_state.get("childLock") in ("CHILDLOCK_ON", True),
            door_open=(
                domain_state.get("doorLock") == "DOORLOCK_OFF"
                if "doorLock" in domain_state
                else (domain_state.get("atLeastOneDoorOpen") in ("OPEN", True) if "atLeastOneDoorOpen" in domain_state else None)
            ),
            supported_programs=supported_programs,
            supported_options=supported_options,
            power_w=power_w,
            consumables=consumables,
            alerts=alerts,
            extra={
                "device_type": dev_type,
                "zones": zones,
                "air_quality": air_quality,
                "pm25": pm25,
                "humidity": humidity,
                "speed_pct": speed_pct,
                "battery": battery_pct,
                "battery_pct": battery_pct,
                "profile": parsed_profile,
                "snapshot": snapshot,
            },
        )

    @staticmethod
    def _as_float(val: Any) -> float | None:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START:
            data: dict[str, Any] = {"command": "Set", "ctrlKey": "basicCtrl", "dataKey": "WMStart"}
        elif command == CMD_PAUSE:
            data = {"command": "Set", "ctrlKey": "basicCtrl", "dataKey": "WMPause"}
        elif command == CMD_STOP:
            data = {"command": "Set", "ctrlKey": "basicCtrl", "dataKey": "WMStop"}
        elif command == CMD_POWER_ON:
            data = {"command": "Operation", "ctrlKey": "basicCtrl", "dataKey": "power", "dataValue": 1}
        elif command == CMD_POWER_OFF:
            data = {"command": "Operation", "ctrlKey": "basicCtrl", "dataKey": "power", "dataValue": 0}
        elif command == CMD_SET_PROGRAM:
            data = {
                "command": "Set",
                "ctrlKey": "course",
                "dataKey": "course",
                "dataValue": params.get("program"),
            }
        elif command == CMD_SET_TEMPERATURE:
            data = {
                "command": "Set",
                "ctrlKey": "temperature",
                "dataKey": "targetTemperature",
                "dataValue": params.get("temperature"),
            }
        elif command == CMD_SET_DELAY_START:
            mins = (
                int(params["seconds"]) // 60
                if "seconds" in params
                else int(params.get("minutes", 0))
            )
            data = {
                "command": "Set",
                "ctrlKey": "reserveTime",
                "dataKey": "reserveTimeMinute",
                "dataValue": mins,
            }
        elif command == CMD_SET_CHILD_LOCK:
            data = {
                "command": "Set",
                "ctrlKey": "basicCtrl",
                "dataKey": "childLock",
                "dataValue": "CHILDLOCK_ON" if params.get("enabled", True) else "CHILDLOCK_OFF",
            }
        elif command == CMD_DOCK_RETURN:
            data = {"command": "Set", "ctrlKey": "basicCtrl", "dataKey": "homing", "dataValue": 1}
        elif command == CMD_RESET_CONSUMABLE:
            data = {
                "command": "Set",
                "ctrlKey": "basicCtrl",
                "dataKey": f"reset_{params.get('key', 'filter')}",
                "dataValue": 1,
            }
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = params.get("value")
            if opt == "holiday":
                opt, val = "ecoFriendly", "ON" if str(val).lower() in ("true", "1", "on") or val is True else "OFF"
            data = {
                "command": "Set",
                "ctrlKey": "basicCtrl",
                "dataKey": opt,
                "dataValue": val,
            }
        else:
            raise ValueError(f"Unsupported LG ThinQ command: {command}")

        await self._request(
            "POST",
            f"/service/devices/{appliance_id}/control-sync",
            json_body=data,
        )
