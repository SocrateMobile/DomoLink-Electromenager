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
from ..models import ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

WHR_API_EU = "https://prod-api.whrcloud.eu"
WHR_API_US = "https://api.whr.com"

_WHR_CATEGORY_MAP: dict[str, ApplianceCategory] = {
    "washer": ApplianceCategory.LAUNDRY,
    "dryer": ApplianceCategory.LAUNDRY,
    "washerdryer": ApplianceCategory.LAUNDRY,
    "dishwasher": ApplianceCategory.DISHWASHER,
    "oven": ApplianceCategory.COOKING,
    "microwave": ApplianceCategory.COOKING,
    "cooktop": ApplianceCategory.COOKING,
    "refrigerator": ApplianceCategory.REFRIGERATION,
    "airconditioner": ApplianceCategory.AIR_TREATMENT,
    "ac": ApplianceCategory.AIR_TREATMENT,
    "coffeemaker": ApplianceCategory.COFFEE,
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

        target_temp = self._as_float(
            flat.get("Cavity_OpSetTemp")
            or flat.get("Sys_OpSetTemp")
            or flat.get("AirConditioner_OpSetTargetTemp")
        )
        current_temp = self._as_float(
            flat.get("Cavity_Temp")
            or flat.get("AirConditioner_Temp")
        )
        rem_sec = self._as_int(
            flat.get("Sys_DisplaySetTimeRemaining")
            or flat.get("WashCavity_TimeRemaining")
        )
        power_raw = flat.get("Sys_OpStatus") or flat.get("Power")
        is_on = (
            str(power_raw).lower() not in ("0", "off", "standby")
            if power_raw is not None
            else None
        )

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
            target_temp=target_temp,
            current_temp=current_temp,
            spin_speed=str(flat["WashCavity_SpinSpeed"]) if flat.get("WashCavity_SpinSpeed") else None,
            supports_power=True,
            is_on=is_on,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=child_lock,
            door_open=str(flat.get("Sys_DoorOpen", "0")) in ("1", "true", "True")
            if "Sys_DoorOpen" in flat
            else None,
            consumables=consumables,
            extra={
                "handoff_compatibility": handoff,
                "local_kitchen_timer": kitchen_timer,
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
        elif command == CMD_RESET_CONSUMABLE:
            body = {"AirConditioner_FilterStatus": "100"}
        else:
            raise ValueError(f"Unsupported Whirlpool command: {command}")

        await self._request(
            "POST",
            "/api/v1/appliance/command",
            json_body={"said": appliance_id, "command": body},
        )
