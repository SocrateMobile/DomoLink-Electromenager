"""Whirlpool (KitchenAid / Hotpoint / Maytag) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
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
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

WHR_API_EU = "https://prod-api.whrcloud.eu"
WHR_API_US = "https://api.whrcloud.com"

_WHR_CATEGORY_MAP: dict[str, ApplianceCategory] = {
    "washer": ApplianceCategory.LAUNDRY,
    "dryer": ApplianceCategory.LAUNDRY,
    "washerdryer": ApplianceCategory.LAUNDRY,
    "dishwasher": ApplianceCategory.DISHWASHER,
    "oven": ApplianceCategory.COOKING,
    "microwave": ApplianceCategory.COOKING,
    "cooktop": ApplianceCategory.COOKING,
    "hood": ApplianceCategory.COOKING,
    "refrigerator": ApplianceCategory.REFRIGERATION,
    "freezer": ApplianceCategory.REFRIGERATION,
    "winecooler": ApplianceCategory.REFRIGERATION,
    "airconditioner": ApplianceCategory.AIR_TREATMENT,
    "ac": ApplianceCategory.AIR_TREATMENT,
    "coffeemaker": ApplianceCategory.COFFEE,
}

_WHR_PROGRAMS_BY_CAT: dict[ApplianceCategory, list[str]] = {
    ApplianceCategory.LAUNDRY: ["Normal", "HeavyDuty", "Towels", "QuickWash", "Delicates", "Sanitize"],
    ApplianceCategory.DISHWASHER: ["Normal", "Heavy", "Sensor", "OneHourWash", "Overnight", "RinseOnly"],
    ApplianceCategory.COOKING: ["Bake", "ConvectBake", "Broil", "KeepWarm", "AirFry", "Clean"],
    ApplianceCategory.REFRIGERATION: ["Normal", "MaxCool", "MaxIce", "VacationMode"],
    ApplianceCategory.AIR_TREATMENT: ["Cool", "Auto", "Dry", "FanOnly", "Eco"],
}


class WhirlpoolAdapter(BaseApplianceAdapter):
    """Adapter for Whirlpool / KitchenAid / Hotpoint / Maytag cloud API."""

    brand_key = "whirlpool"
    display_name = "Whirlpool"
    supports_local = False

    def _base_url(self) -> str:
        if str(self.config.get(CONF_REGION, "eu")).lower() == "us":
            return WHR_API_US
        return WHR_API_EU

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
        data: dict[str, Any] | None = None,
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
                data=data,
                headers=headers if headers is not None else self._headers(),
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(f"Whirlpool authentication failed (HTTP {resp.status})")
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(f"Whirlpool API error {resp.status}: {text[:200]}")
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"appliances": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Whirlpool connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)

        if refresh_token:
            payload = await self._request(
                "POST",
                "/oauth/token",
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            token = payload.get("access_token")
            if not token:
                raise AdapterAuthError("Whirlpool OAuth refresh returned no access_token")
            self.config[CONF_TOKEN] = token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            return {
                CONF_TOKEN: token,
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
                "account_id": payload.get("accountId", self.config.get("account_id")),
            }

        if username and password and not self.config.get(CONF_TOKEN):
            payload = await self._request(
                "POST",
                "/oauth/token",
                data={
                    "grant_type": "password",
                    "username": username,
                    "password": password,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            token = payload.get("access_token")
            if not token:
                raise AdapterAuthError("Whirlpool login returned no access_token")
            self.config[CONF_TOKEN] = token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            if payload.get("accountId"):
                self.config["account_id"] = payload["accountId"]
            return {
                CONF_TOKEN: token,
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
                "account_id": self.config.get("account_id"),
            }

        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing Whirlpool credentials or token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        account_id = self.config.get("account_id")
        if not account_id:
            user_details = await self._request("GET", "/api/v1/getUserDetails")
            account_id = user_details.get("accountId") or user_details.get("id")
            if account_id:
                self.config["account_id"] = account_id

        list_path = (
            f"/api/v1/appliance/all/account/{account_id}"
            if account_id
            else "/api/v1/appliance/all"
        )
        list_resp = await self._request("GET", list_path)
        raw_appliances = list_resp.get("appliances") or list_resp.get(str(account_id), [])
        if isinstance(list_resp, dict) and not raw_appliances and "data" in list_resp:
            raw_appliances = list_resp["data"]

        devices: list[ApplianceDevice] = []
        for raw in raw_appliances:
            said = str(raw.get("SAID") or raw.get("said") or "")
            if not said:
                continue
            detail = await self._request("GET", f"/api/v1/appliance/data/{said}")
            devices.append(self.normalize_appliance(raw, detail))
        return devices

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        detail: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        said = str(raw.get("SAID") or raw.get("said") or "")
        attrs = (detail or {}).get("attributes") or raw.get("attributes") or {}
        # Flatten {"value": ...} attribute entries
        flat: dict[str, Any] = {
            k: (v.get("value") if isinstance(v, dict) and "value" in v else v)
            for k, v in attrs.items()
        }

        raw_cat = str(
            raw.get("APPLIANCE_TYPE") or raw.get("category") or raw.get("type") or ""
        ).lower().replace(" ", "")
        category = _WHR_CATEGORY_MAP.get(raw_cat, self.infer_category(raw_cat))

        online = str(flat.get("Online", raw.get("online", "1"))).lower() in ("1", "true", "online")
        cycle_raw = (
            flat.get("Cavity_CycleStatus")
            or flat.get("WashCavity_CycleStatus")
            or flat.get("Sys_OpStatus")
            or flat.get("CycleStatus")
        )
        state = self.normalize_state(self._map_cycle_status(cycle_raw))
        if not online:
            state = "offline"

        control_lock = flat.get("ControlLock")
        if control_lock is None:
            control_lock = flat.get("Sys_DisplaySetControlLock")
        child_lock = (
            str(control_lock).lower() in ("1", "true", "on", "locked")
            if control_lock is not None
            else None
        )

        handoff = flat.get("HandoffCompatibility")
        kitchen_timer = {
            "active": flat.get("LocalKitchenTimer"),
            "remaining_seconds": self._as_int(flat.get("KitchenTimer_TimeRemaining")),
        }

        consumables: list[ConsumableItem] = []
        ac_filter = flat.get("AirConditioner_FilterStatus") or flat.get("FilterStatus")
        if ac_filter is not None:
            pct = int(ac_filter) if str(ac_filter).isdigit() else (15 if str(ac_filter).lower() in ("replace", "dirty") else 90)
            consumables.append(
                self.build_consumable("ac_filter", "Filtre climatiseur", pct, resettable=True)
            )
        wf = flat.get("WaterFilter_UsagePct") or flat.get("Refrigerator_WaterFilterStatus")
        if wf is not None:
            consumables.append(self.build_consumable("water_filter", "Filtre à eau", int(wf), resettable=True))
        for idx in ("1", "2"):
            bd = flat.get(f"BulkDispense{idx}_Level")
            if bd is not None:
                consumables.append(self.build_consumable(f"bulk_dispense_{idx}", f"Load & Go {idx}", int(bd)))

        alerts: list[ApplianceAlert] = []
        fault = flat.get("Sys_FaultCode") or flat.get("FaultCode")
        if fault and str(fault) not in ("0", "none", "None", ""):
            alerts.append(self.build_alert(f"whr_fault_{fault}", "critical", f"Défaut Whirlpool : {fault}"))

        zones: list[dict[str, Any]] = []
        for z_label, cur_k, tgt_k in (
            ("Réfrigérateur", "Refrigerator_Temp", "Refrigerator_OpSetTemp"),
            ("Congélateur", "Freezer_Temp", "Freezer_OpSetTemp"),
            ("Cavité supérieure", "Cavity_Upper_Temp", "Cavity_Upper_OpSetTemp"),
            ("Cavité inférieure", "Cavity_Lower_Temp", "Cavity_Lower_OpSetTemp"),
        ):
            cv = self._as_float(flat.get(cur_k))
            tv = self._as_float(flat.get(tgt_k))
            if cv is not None or tv is not None:
                zones.append({"name": z_label, "current_temp": cv, "target_temp": tv})

        target_temp = self._as_float(
            flat.get("Cavity_OpSetTemp")
            or flat.get("Sys_OpSetTemp")
            or flat.get("AirConditioner_OpSetTargetTemp")
            or flat.get("Refrigerator_OpSetTemp")
        )
        current_temp = self._as_float(
            flat.get("Cavity_Temp")
            or flat.get("AirConditioner_Temp")
            or flat.get("Refrigerator_Temp")
        )
        rem_sec = self._as_int(
            flat.get("Sys_DisplaySetTimeRemaining")
            or flat.get("WashCavity_TimeRemaining")
        )
        delay_sec = self._as_int(flat.get("Cavity_TimeStatusDelayTimeRemaining"))
        core_temp = self._as_float(flat.get("MeatProbe_Temp"))
        core_target = self._as_float(flat.get("MeatProbe_TargetTemp"))
        humidity = self._as_float(flat.get("AirConditioner_Humidity"))
        fan_speed = flat.get("AirConditioner_OpSetFanSpeed")
        power_raw = flat.get("Sys_OpStatus") or flat.get("Power")
        is_on = (
            str(power_raw).lower() not in ("0", "off", "standby")
            if power_raw is not None
            else None
        )

        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.LAUNDRY:
            supported_options["spin_speed"] = ["Low", "Medium", "High", "Max"]
            supported_options["dryness_level"] = ["Less", "Normal", "More"]
        elif category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["true", "false"]
            supported_options["max_cool"] = ["true", "false"]
            supported_options["max_ice"] = ["true", "false"]
        elif category == ApplianceCategory.AIR_TREATMENT:
            supported_options["fan_speed"] = ["Auto", "Low", "Medium", "High"]

        return ApplianceDevice(
            uid=self.make_uid(said),
            entry_id=self.entry_id,
            native_id=said,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("MODEL_NO") or raw.get("modelNumber") or said),
            name=str(raw.get("APPLIANCE_NAME") or raw.get("name") or said),
            category=category,
            connection_mode="cloud_rest",
            online=online,
            state=state,
            program_name=str(flat.get("WashCavity_Cycle") or flat.get("Cavity_Cycle") or "") or None,
            remaining_seconds=rem_sec,
            delay_start_seconds=delay_sec,
            target_temp=target_temp,
            current_temp=current_temp,
            spin_speed=str(flat["WashCavity_SpinSpeed"]) if flat.get("WashCavity_SpinSpeed") else None,
            dryness_level=str(flat["DryCavity_DrynessLevel"]) if flat.get("DryCavity_DrynessLevel") else None,
            supports_power=True,
            is_on=is_on,
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start=category in (ApplianceCategory.LAUNDRY, ApplianceCategory.DISHWASHER, ApplianceCategory.COOKING),
            child_lock=child_lock,
            door_open=str(flat.get("Sys_DoorOpen", "0")) in ("1", "true", "True")
            if "Sys_DoorOpen" in flat
            else None,
            supported_programs=list(_WHR_PROGRAMS_BY_CAT.get(category, [])),
            supported_options=supported_options,
            consumables=consumables,
            alerts=alerts,
            extra={
                "handoff_compatibility": handoff,
                "local_kitchen_timer": kitchen_timer,
                "zones": zones,
                "core_temp": core_temp,
                "core_target_temp": core_target,
                "humidity": humidity,
                "speed_pct": fan_speed,
                "attributes": flat,
            },
        )

    @staticmethod
    def _map_cycle_status(raw: Any) -> str:
        if raw is None:
            return "idle"
        s = str(raw).strip().lower()
        code_map = {
            "0": "idle",
            "1": "idle",
            "2": "running",
            "3": "paused",
            "4": "delayed",
            "5": "finished",
            "6": "error",
        }
        return code_map.get(s, s)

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

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START:
            body: dict[str, Any] = {"Sys_OpStatus": "2"}
        elif command == CMD_PAUSE:
            body = {"Sys_OpStatus": "3"}
        elif command == CMD_STOP:
            body = {"Sys_OpStatus": "1"}
        elif command == CMD_POWER_ON:
            body = {"Sys_OpStatus": "1"}
        elif command == CMD_POWER_OFF:
            body = {"Sys_OpStatus": "0"}
        elif command == CMD_SET_CHILD_LOCK:
            body = {"ControlLock": "1" if params.get("enabled", True) else "0"}
        elif command == CMD_SET_TEMPERATURE:
            body = {"Cavity_OpSetTemp": str(params.get("temperature"))}
        elif command == CMD_SET_PROGRAM:
            body = {"WashCavity_Cycle": str(params.get("program"))}
        elif command == CMD_SET_DELAY_START:
            secs = int(params["seconds"]) if "seconds" in params else int(params.get("minutes", 0)) * 60
            body = {"Cavity_TimeSetDelayTime": str(secs)}
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = params.get("value")
            is_true = str(val).lower() in ("true", "1", "on") or val is True
            opt_map = {
                "holiday": ("Refrigerator_VacationMode", "1" if is_true else "0"),
                "max_cool": ("Refrigerator_MaxCool", "1" if is_true else "0"),
                "max_ice": ("IceMaker_MaxIce", "1" if is_true else "0"),
                "spin_speed": ("WashCavity_SpinSpeed", str(val)),
                "dryness_level": ("DryCavity_DrynessLevel", str(val)),
                "fan_speed": ("AirConditioner_OpSetFanSpeed", str(val)),
                "extra_rinse": ("WashCavity_ExtraRinse", "1" if is_true else "0"),
                "steam": ("Cavity_CycleSetSteamEnable", "1" if is_true else "0"),
            }
            k, v = opt_map.get(opt, (opt or "option", str(val)))
            body = {k: v}
        elif command == CMD_RESET_CONSUMABLE:
            key = str(params.get("key", "ac_filter"))
            body = {"WaterFilter_UsagePct": "100"} if "water" in key else {"AirConditioner_FilterStatus": "100"}
        else:
            raise ValueError(f"Unsupported Whirlpool command: {command}")

        await self._request(
            "POST",
            "/api/v1/appliance/command",
            json_body={"said": appliance_id, "command": body},
        )
