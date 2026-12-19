"""Electrolux / AEG / Zanussi adapter."""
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
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

ELECTROLUX_API_DELTA = "https://api.delta.electrolux.com"
ELECTROLUX_API_APAC = "https://api.ap.ecp.electrolux.com"

_ELUX_STATE_MAP: dict[str, str] = {
    "IDLE": "idle",
    "READY_TO_START": "idle",
    "RUNNING": "running",
    "PAUSED": "paused",
    "DELAYED_START": "delayed",
    "END_OF_CYCLE": "finished",
    "OFF": "idle",
    "ERROR": "error",
}


class ElectroluxAdapter(BaseApplianceAdapter):
    """Adapter for Electrolux / AEG / Zanussi (Delta / ECP & HACL properties)."""

    brand_key = "electrolux"
    display_name = "Electrolux"
    supports_local = True

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"http://{host}"
            return host
        if str(self.config.get(CONF_REGION, "eu")).lower() in ("ap", "apac", "au"):
            return ELECTROLUX_API_APAC
        return ELECTROLUX_API_DELTA

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.config.get(CONF_TOKEN, '')}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.config.get(CONF_API_KEY):
            headers["x-api-key"] = str(self.config[CONF_API_KEY])
        return headers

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
                    raise AdapterAuthError(f"Electrolux authentication failed (HTTP {resp.status})")
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Electrolux API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"appliances": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Electrolux connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        if refresh_token:
            resp = await self._request(
                "POST",
                "/api/v1/token/refresh",
                json_body={"refreshToken": refresh_token},
            )
            token = resp.get("accessToken")
            if not token:
                raise AdapterAuthError("Electrolux token refresh returned no accessToken")
            self.config[CONF_TOKEN] = token
            if resp.get("refreshToken"):
                self.config[CONF_REFRESH_TOKEN] = resp["refreshToken"]
            return {
                CONF_TOKEN: token,
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
            }

        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if username and password and not self.config.get(CONF_TOKEN):
            resp = await self._request(
                "POST",
                "/api/v1/login",
                json_body={"username": username, "password": password},
                headers={"Content-Type": "application/json"},
            )
            token = resp.get("accessToken")
            if not token:
                raise AdapterAuthError("Electrolux login returned no accessToken")
            self.config[CONF_TOKEN] = token
            return {CONF_TOKEN: token}

        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing Electrolux credentials or token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/api/v1/appliances")
        raw_list = resp.get("appliances") or resp.get("data") or []
        devices: list[ApplianceDevice] = []
        for raw in raw_list:
            app_id = str(raw.get("applianceId") or raw.get("id") or "")
            if not app_id:
                continue
            state_resp = await self._request("GET", f"/api/v1/appliances/{app_id}/state")
            devices.append(self.normalize_appliance(raw, state_resp))
        return devices

    @staticmethod
    def parse_hacl_properties(state_payload: dict[str, Any]) -> dict[str, Any]:
        """Parse HACL properties from either reported dict or HACL list."""
        reported = dict(state_payload.get("properties", {}).get("reported", {}))
        for sub_key in ("userSelections", "fridge", "freezer", "extraZone", "fCMiscellaneousState"):
            sub = reported.get(sub_key)
            if isinstance(sub, dict):
                for k, v in sub.items():
                    reported.setdefault(k, v)
        for item in state_payload.get("hacl", []):
            name = item.get("propertyName") or item.get("haclCode")
            if not name:
                continue
            val = (
                item.get("numberValue")
                if item.get("numberValue") is not None
                else item.get("stringValue", item.get("value"))
            )
            reported[name] = val
        return reported

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        state_payload: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        app_id = str(raw.get("applianceId") or raw.get("id") or "")
        info = raw.get("applianceData") or raw
        app_type = str(info.get("applianceType") or info.get("deviceType") or "")
        category = (
            ApplianceCategory.DISHWASHER
            if "dish" in app_type.lower()
            else self.infer_category(app_type)
        )

        props = self.parse_hacl_properties(state_payload or {})
        raw_state = str(props.get("applianceState") or props.get("APPLIANCE_STATE") or "IDLE").upper()
        state = _ELUX_STATE_MAP.get(raw_state, self.normalize_state(raw_state))
        online = str(props.get("connectivityState", "connected")).lower() == "connected"
        if not online:
            state = "offline"

        oven_phase = props.get("OVEN_FUNCTION_CURRENT_PHASE") or props.get("ovenFunctionCurrentPhase")
        program_phase = str(oven_phase) if oven_phase is not None else props.get("cyclePhase")

        consumables: list[ConsumableItem] = []
        for prop_key, item_key, label in (
            ("airFilterState", "air_filter", "Filtre à air"),
            ("waterFilterState", "water_filter", "Filtre à eau"),
            ("humidityFilterState", "humidity_filter", "Filtre d'humidité"),
            ("adTankADetergentLevel", "autodose_detergent", "AutoDose Lessive"),
            ("adTankBSoftenerLevel", "autodose_softener", "AutoDose Adoucissant"),
            ("FilterLife", "filter_life", "Filtre purificateur"),
            ("filterLife_1", "hepa_filter", "Filtre HEPA"),
        ):
            val = props.get(prop_key) or props.get(prop_key.upper())
            if val is not None:
                pct = int(val) if isinstance(val, (int, float)) else (15 if str(val).upper() == "REPLACE" else 90)
                consumables.append(self.build_consumable(item_key, label, pct, resettable=True))

        alerts: list[ApplianceAlert] = []
        if props.get("rinseAidState") == "LOW":
            alerts.append(self.build_alert("rinse_aid_low", "warning", "Liquide de rinçage bas"))
        if props.get("saltState") == "LOW":
            alerts.append(self.build_alert("salt_low", "warning", "Sel régénérant bas"))
        if props.get("waterTankEmpty") is True:
            alerts.append(self.build_alert("water_tank_empty", "warning", "Réservoir d'eau vide"))

        zones: list[dict[str, Any]] = []
        reported_raw = (state_payload or {}).get("properties", {}).get("reported", {})
        for z_key, z_label in (("fridge", "Réfrigérateur"), ("freezer", "Congélateur"), ("extraZone", "Zone extra")):
            z_blk = reported_raw.get(z_key)
            if isinstance(z_blk, dict):
                zones.append({
                    "name": z_label,
                    "current_temp": z_blk.get("temperatureC"),
                    "target_temp": z_blk.get("targetTemperatureC"),
                })

        pm25 = props.get("pm25") or props.get("PM2_5")
        humidity = props.get("Humidity") or props.get("humidity")
        air_quality = (
            {
                "pm1": props.get("pm1"),
                "pm25": pm25,
                "pm10": props.get("pm10"),
                "voc": props.get("tvoc"),
                "co2": props.get("eco2"),
                "humidity": humidity,
            }
            if any(props.get(k) is not None for k in ("pm25", "PM2_5", "tvoc", "eco2"))
            else None
        )
        fanspeed = props.get("Fanspeed") or props.get("hoodFanLevel")
        speed_pct = min(100, int(fanspeed) * 11) if isinstance(fanspeed, (int, float)) else None
        battery_pct = props.get("batteryStatus")
        core_temp = props.get("foodProbeTemperatureC")
        core_target = props.get("targetFoodProbeTemperatureC")

        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.LAUNDRY:
            supported_options["spin_speed"] = ["400", "800", "1000", "1200", "1400", "1600"]
            supported_options["steam"] = ["off", "low", "medium", "high"]
        elif category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["true", "false"]
            supported_options["fast_cool"] = ["true", "false"]
            supported_options["fast_freeze"] = ["true", "false"]
        elif category == ApplianceCategory.AIR_TREATMENT:
            supported_options["work_mode"] = ["Auto", "Manual", "Quiet", "Smart"]
            supported_options["ionizer"] = ["true", "false"]

        target_temp = props.get("targetTemperatureC") or props.get("targetTemperature")
        current_temp = props.get("displayTemperatureC") or props.get("cavityTemperatureC") or props.get("Temp")
        rem_sec = props.get("timeToEnd")
        delay_sec = props.get("startTime")

        return ApplianceDevice(
            uid=self.make_uid(app_id),
            entry_id=self.entry_id,
            native_id=app_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(info.get("modelName") or app_type or app_id),
            name=str(info.get("applianceName") or info.get("modelName") or app_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=online,
            state=state,
            program_name=props.get("program") or props.get("programUID") or props.get("OVEN_PROGRAM") or props.get("Workmode"),
            program_phase=program_phase,
            remaining_seconds=int(rem_sec) if rem_sec is not None else None,
            delay_start_seconds=int(delay_sec) if delay_sec is not None else None,
            target_temp=float(target_temp) if target_temp is not None else None,
            current_temp=float(current_temp) if current_temp is not None else None,
            spin_speed=f"{props['spinSpeed']} rpm" if props.get("spinSpeed") else None,
            dryness_level=str(props["drynessValue"]) if props.get("drynessValue") is not None else None,
            supports_power=True,
            is_on=raw_state != "OFF",
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start=category in (ApplianceCategory.LAUNDRY, ApplianceCategory.DISHWASHER, ApplianceCategory.COOKING),
            remote_start_ready=props.get("remoteControl") in ("ENABLED", True),
            child_lock=bool(props["childLock"]) if "childLock" in props else None,
            door_open=props.get("doorState") == "OPEN" if "doorState" in props else None,
            supported_options=supported_options,
            consumables=consumables,
            alerts=alerts,
            extra={
                "oven_function_current_phase": oven_phase,
                "zones": zones,
                "air_quality": air_quality,
                "pm25": pm25,
                "humidity": humidity,
                "speed_pct": speed_pct,
                "core_temp": core_temp,
                "core_target_temp": core_target,
                "battery": battery_pct,
                "battery_pct": battery_pct,
                "hacl_properties": props,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START:
            body: dict[str, Any] = {"executeCommand": "START"}
        elif command == CMD_PAUSE:
            body = {"executeCommand": "PAUSE"}
        elif command == CMD_STOP:
            body = {"executeCommand": "STOPRESET"}
        elif command == CMD_POWER_ON:
            body = {"executeCommand": "ON"}
        elif command == CMD_POWER_OFF:
            body = {"executeCommand": "OFF"}
        elif command == CMD_DOCK_RETURN:
            body = {"executeCommand": "HOME"}
        elif command == CMD_SET_PROGRAM:
            body = {"program": params.get("program")}
        elif command == CMD_SET_TEMPERATURE:
            body = {"targetTemperatureC": params.get("temperature")}
        elif command == CMD_SET_DELAY_START:
            secs = int(params["seconds"]) if "seconds" in params else int(params.get("minutes", 0)) * 60
            body = {"startTime": secs}
        elif command == CMD_SET_CHILD_LOCK:
            body = {"childLock": bool(params.get("enabled", True))}
        elif command == CMD_RESET_CONSUMABLE:
            body = {"resetConsumable": params.get("key", "filter")}
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = params.get("value")
            is_true = str(val).lower() in ("true", "1", "on") or val is True
            opt_map = {
                "holiday": ("vacationHolidayMode", is_true),
                "fast_cool": ("fastCool", is_true),
                "fast_freeze": ("fastFreeze", is_true),
                "work_mode": ("Workmode", val),
                "ionizer": ("Ionizer", is_true),
                "speed_pct": ("Fanspeed", max(1, min(9, int(val) // 11)) if str(val).isdigit() else val),
                "spin_speed": ("analogSpinSpeed", val),
                "steam": ("steamValue", val),
            }
            k, v = opt_map.get(opt, (opt, val))
            body = {k: v}
        else:
            raise ValueError(f"Unsupported Electrolux command: {command}")

        await self._request(
            "PUT",
            f"/api/v1/appliances/{appliance_id}/command",
            json_body=body,
        )
