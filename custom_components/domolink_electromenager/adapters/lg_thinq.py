"""LG ThinQ (v1/v2 REST + mTLS profile) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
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
from ..models import ApplianceCategory, ApplianceDevice
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

THINQ_KIC_BASE = "https://kic-service.lgthinq.com:46030/v1"

_THINQ_TYPE_MAP: dict[str, ApplianceCategory] = {
    "LAUNDRY": ApplianceCategory.LAUNDRY,
    "WASHER": ApplianceCategory.LAUNDRY,
    "DRYER": ApplianceCategory.LAUNDRY,
    "WASHTOWER": ApplianceCategory.LAUNDRY,
    "STYLER": ApplianceCategory.LAUNDRY,
    "REFRIGERATOR": ApplianceCategory.REFRIGERATION,
    "DISHWASHER": ApplianceCategory.DISHWASHER,
    "OVEN": ApplianceCategory.COOKING,
    "AIRCON": ApplianceCategory.AIR_TREATMENT,
    "AIR_PURIFIER": ApplianceCategory.AIR_TREATMENT,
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
            "rinse_hold": "paused",
            "pause": "paused",
            "reserved": "delayed",
            "end": "finished",
            "complete": "finished",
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

        target_temp = (
            domain_state.get("targetTemperature")
            or domain_state.get("fridgeTemp")
            or domain_state.get("tempControl")
        )
        current_temp = domain_state.get("currentTemperature") or domain_state.get("tempUnit")

        parsed_profile = self.parse_profile(profile)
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
            remaining_seconds=remaining_seconds,
            target_temp=self._as_float(target_temp),
            current_temp=self._as_float(current_temp),
            spin_speed=str(domain_state["spin"]) if domain_state.get("spin") else None,
            dryness_level=str(domain_state["dryLevel"]) if domain_state.get("dryLevel") else None,
            supports_power=True,
            is_on=raw_state != "power_off",
            supports_start_pause=True,
            supports_stop=True,
            remote_start_ready=domain_state.get("remoteStart") in ("REMOTE_START_ON", True),
            child_lock=domain_state.get("childLock") in ("CHILDLOCK_ON", True),
            door_open=domain_state.get("doorLock") == "DOORLOCK_OFF"
            if "doorLock" in domain_state
            else None,
            extra={
                "device_type": dev_type,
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
        else:
            raise ValueError(f"Unsupported LG ThinQ command: {command}")

        await self._request(
            "POST",
            f"/service/devices/{appliance_id}/control-sync",
            json_body=data,
        )
