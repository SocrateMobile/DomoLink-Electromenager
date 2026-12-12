"""Electrolux / AEG / Zanussi adapter."""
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
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceCategory, ApplianceDevice, ConsumableItem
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
        ):
            val = props.get(prop_key) or props.get(prop_key.upper())
            if val is not None:
                pct = int(val) if isinstance(val, (int, float)) else (15 if str(val).upper() == "REPLACE" else 90)
                consumables.append(self.build_consumable(item_key, label, pct, resettable=True))

        target_temp = props.get("targetTemperatureC") or props.get("targetTemperature")
        current_temp = props.get("displayTemperatureC") or props.get("cavityTemperatureC")
        rem_sec = props.get("timeToEnd")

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
            program_name=props.get("program") or props.get("OVEN_PROGRAM"),
            program_phase=program_phase,
            remaining_seconds=int(rem_sec) if rem_sec is not None else None,
            target_temp=float(target_temp) if target_temp is not None else None,
            current_temp=float(current_temp) if current_temp is not None else None,
            spin_speed=f"{props['spinSpeed']} rpm" if props.get("spinSpeed") else None,
            supports_power=True,
            is_on=raw_state != "OFF",
            supports_start_pause=True,
            supports_stop=True,
            remote_start_ready=props.get("remoteControl") in ("ENABLED", True),
            door_open=props.get("doorState") == "OPEN" if "doorState" in props else None,
            consumables=consumables,
            extra={
                "oven_function_current_phase": oven_phase,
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
        elif command == CMD_SET_PROGRAM:
            body = {"program": params.get("program")}
        elif command == CMD_SET_TEMPERATURE:
            body = {"targetTemperatureC": params.get("temperature")}
        else:
            raise ValueError(f"Unsupported Electrolux command: {command}")

        await self._request(
            "PUT",
            f"/api/v1/appliances/{appliance_id}/command",
            json_body=body,
        )
