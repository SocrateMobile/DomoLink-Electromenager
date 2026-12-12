"""Samsung SmartThings (samsungce.* & oic.d.*) adapter."""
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
    CONF_HOST,
    CONF_REFRESH_TOKEN,
    CONF_TOKEN,
    CONF_USE_LOCAL,
)
from ..models import ApplianceCategory, ApplianceDevice
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

SMARTTHINGS_API_BASE = "https://api.smartthings.com/v1"
SMARTTHINGS_OAUTH_URL = "https://api.smartthings.com/oauth/token"

_OIC_TYPE_MAP: dict[str, ApplianceCategory] = {
    "oic.d.washer": ApplianceCategory.LAUNDRY,
    "oic.d.dryer": ApplianceCategory.LAUNDRY,
    "oic.d.dishwasher": ApplianceCategory.DISHWASHER,
    "oic.d.oven": ApplianceCategory.COOKING,
    "oic.d.range": ApplianceCategory.COOKING,
    "oic.d.microwave": ApplianceCategory.COOKING,
    "oic.d.refrigerator": ApplianceCategory.REFRIGERATION,
    "oic.d.robotcleaner": ApplianceCategory.ROBOT_VACUUM,
    "oic.d.airconditioner": ApplianceCategory.AIR_TREATMENT,
    "oic.d.airpurifier": ApplianceCategory.AIR_TREATMENT,
    "x.com.samsung.d.shoedresser": ApplianceCategory.LAUNDRY,
}


class SmartThingsAdapter(BaseApplianceAdapter):
    """Adapter for Samsung SmartThings cloud & local Matter/LAN."""

    brand_key = "smartthings"
    display_name = "Samsung"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._device_caps: dict[str, list[str]] = {}

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"http://{host}"
            return host
        return SMARTTHINGS_API_BASE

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
                    raise AdapterAuthError(
                        f"SmartThings authentication failed (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"SmartThings API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"items": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"SmartThings connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        if refresh_token:
            payload = await self._request(
                "POST",
                SMARTTHINGS_OAUTH_URL,
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            token = payload.get("access_token")
            if not token:
                raise AdapterAuthError("SmartThings OAuth refresh returned no access_token")
            self.config[CONF_TOKEN] = token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            return {
                CONF_TOKEN: token,
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
            }
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing SmartThings OAuth bearer token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/devices")
        items = resp.get("items", [])
        devices: list[ApplianceDevice] = []
        for raw in items:
            dev_id = str(raw.get("deviceId", ""))
            if not dev_id:
                continue
            status_resp = await self._request("GET", f"/devices/{dev_id}/status")
            devices.append(self.normalize_appliance(raw, status_resp))
        return devices

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        status_payload: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        dev_id = str(raw.get("deviceId", ""))
        ocf = raw.get("ocf", {})
        oic_type = str(ocf.get("ocfDeviceType") or raw.get("deviceTypeName") or "").lower()
        category = _OIC_TYPE_MAP.get(oic_type, self.infer_category(oic_type or raw.get("label")))

        main = (status_payload or {}).get("components", {}).get("main", {})
        cap_names = list(main.keys())
        self._device_caps[dev_id] = cap_names

        # Determine operational state across SmartThings capabilities
        raw_state = "idle"
        program_phase = None
        remaining_seconds: int | None = None
        target_temp: float | None = None
        current_temp: float | None = None

        for cap_key in (
            "washerOperatingState",
            "samsungce.washerOperatingState",
            "dishwasherOperatingState",
            "samsungce.dishwasherOperatingState",
            "ovenOperatingState",
            "samsungce.ovenOperatingState",
            "robotCleanerOperatingState",
            "shoeDresserOperatingState",
            "samsungce.shoeDresserOperatingState",
        ):
            if cap_key in main:
                cap = main[cap_key]
                raw_state = (
                    cap.get("machineState", {}).get("value")
                    or cap.get("operatingState", {}).get("value")
                    or raw_state
                )
                program_phase = (
                    cap.get("washerJobState", {}).get("value")
                    or cap.get("dishwasherJobState", {}).get("value")
                    or cap.get("ovenJobState", {}).get("value")
                    or program_phase
                )
                rem = cap.get("remainingTime", {}).get("value")
                if isinstance(rem, (int, float)):
                    remaining_seconds = int(rem) * 60 if rem < 1000 else int(rem)
                if "ovenSetpoint" in cap:
                    target_temp = self._as_float(cap["ovenSetpoint"].get("value"))
                break

        if "dishwasherJobState" in main and not program_phase:
            program_phase = main["dishwasherJobState"].get("dishwasherJobState", {}).get("value")
            category = ApplianceCategory.DISHWASHER
        if "robotCleanerOperatingState" in main:
            category = ApplianceCategory.ROBOT_VACUUM
        if "shoeDresserOperatingState" in main or "samsungce.shoeDresserOperatingState" in main:
            category = ApplianceCategory.LAUNDRY

        if "temperatureMeasurement" in main:
            current_temp = self._as_float(
                main["temperatureMeasurement"].get("temperature", {}).get("value")
            )
        if target_temp is None and "thermostatCoolingSetpoint" in main:
            target_temp = self._as_float(
                main["thermostatCoolingSetpoint"].get("coolingSetpoint", {}).get("value")
            )

        switch_val = main.get("switch", {}).get("switch", {}).get("value")
        is_on = switch_val == "on" if switch_val is not None else None
        door_val = main.get("samsungce.doorState", {}).get("doorState", {}).get("value")
        door_open = door_val == "open" if door_val is not None else None

        always_on = (
            main.get("samsungce.alwaysOnSensing", {}).get("alwaysOnSensing", {}).get("value")
            or main.get("alwaysOnSensing", {}).get("status", {}).get("value")
        )
        power_w = self._as_float(main.get("powerMeter", {}).get("power", {}).get("value"))
        energy_total = self._as_float(main.get("energyMeter", {}).get("energy", {}).get("value"))

        remote_val = main.get("remoteControlStatus", {}).get("remoteControlEnabled", {}).get("value")

        return ApplianceDevice(
            uid=self.make_uid(dev_id),
            entry_id=self.entry_id,
            native_id=dev_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(ocf.get("modelNumber") or raw.get("name") or oic_type or dev_id),
            name=str(raw.get("label") or raw.get("name") or dev_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=True,
            state=self.normalize_state(raw_state),
            program_phase=str(program_phase) if program_phase is not None else None,
            remaining_seconds=remaining_seconds,
            target_temp=target_temp,
            current_temp=current_temp,
            supports_power="switch" in main,
            is_on=is_on,
            supports_start_pause=True,
            supports_stop=True,
            remote_start_ready=bool(remote_val) if remote_val is not None else None,
            door_open=door_open,
            power_w=power_w,
            energy_kwh_total=energy_total,
            extra={
                "oic_device_type": oic_type,
                "capabilities": cap_names,
                "always_on_sensing": always_on,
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
        caps = self._device_caps.get(appliance_id, [])
        op_cap = next(
            (
                c
                for c in (
                    "washerOperatingState",
                    "dishwasherOperatingState",
                    "ovenOperatingState",
                    "robotCleanerOperatingState",
                    "shoeDresserOperatingState",
                )
                if c in caps
            ),
            "washerOperatingState",
        )

        if command == CMD_START:
            st_cmd = {
                "component": "main",
                "capability": op_cap,
                "command": "setMachineState",
                "arguments": ["run"],
            }
        elif command == CMD_PAUSE:
            st_cmd = {
                "component": "main",
                "capability": op_cap,
                "command": "setMachineState",
                "arguments": ["pause"],
            }
        elif command == CMD_STOP:
            st_cmd = {
                "component": "main",
                "capability": op_cap,
                "command": "setMachineState",
                "arguments": ["stop"],
            }
        elif command in (CMD_POWER_ON, CMD_POWER_OFF):
            st_cmd = {
                "component": "main",
                "capability": "switch",
                "command": "on" if command == CMD_POWER_ON else "off",
                "arguments": [],
            }
        elif command == CMD_SET_PROGRAM:
            st_cmd = {
                "component": "main",
                "capability": "samsungce.washerCycle",
                "command": "setWasherCycle",
                "arguments": [params.get("program")],
            }
        elif command == CMD_SET_TEMPERATURE:
            st_cmd = {
                "component": "main",
                "capability": "ovenOperatingState",
                "command": "start",
                "arguments": [{"setpoint": params.get("temperature")}],
            }
        else:
            raise ValueError(f"Unsupported SmartThings command: {command}")

        await self._request(
            "POST",
            f"/devices/{appliance_id}/commands",
            json_body={"commands": [st_cmd]},
        )
