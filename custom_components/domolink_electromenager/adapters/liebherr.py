"""Liebherr SmartDevice adapter (Local HomeAPI + Cloud mobile-api)."""
from __future__ import annotations

from typing import Any

import aiohttp

from ..const import (
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SET_CHILD_LOCK,
    CMD_SET_NUMERIC,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CONF_API_KEY,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

CLOUD_BASE_URL = "https://mobile-api.smartdevice.liebherr.com/v1"

LIEBHERR_MODES = (
    "SuperCool",
    "SuperFrost",
    "HydroBreeze",
    "IceMaker",
    "MaxIce",
    "BioFreshPlus",
    "HolidayMode",
    "PartyMode",
    "NightMode",
    "SabbathMode",
    "EnergySaver",
    "BottleTimer",
    "CleaningMode",
    "VarioTemp",
    "AutoDoor",
    "PresentationLight",
    "MoodLight",
    "SmartGrid",
)


class LiebherrAdapter(BaseApplianceAdapter):
    """Adapter for Liebherr SmartDevice refrigerators, freezers, and wine cabinets."""

    brand_key = "liebherr"
    display_name = "Liebherr"
    supports_local = True

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(session, config, entry_id)
        self._token: str | None = config.get(CONF_TOKEN)
        self._api_key: str | None = config.get(CONF_API_KEY)
        self._host: str | None = config.get(CONF_HOST)
        self._port: int = int(config.get(CONF_PORT) or 80)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._api_key)
        )

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._api_key)

    def _base_url(self) -> str:
        if self._is_local:
            return f"http://{self._host}:{self._port}/api/v1"
        return CLOUD_BASE_URL

    def _headers(self) -> dict[str, str]:
        if self._is_local:
            return {"api-key": self._api_key or "", "Accept": "application/json"}
        return {
            "Authorization": f"Bearer {self._token or ''}",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base_url()}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Liebherr authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Liebherr API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Liebherr connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._is_local:
            # Verify local HomeAPI key with a lightweight devices ping
            await self._request("GET", "/devices")
            return None

        if self._token:
            return None

        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError(
                "Liebherr requires local host+api_key or cloud token/credentials"
            )

        try:
            async with self.session.post(
                f"{CLOUD_BASE_URL}/auth/login",
                json={"username": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Liebherr cloud credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"Liebherr auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Liebherr auth error: {err}") from err

        token = data.get("access_token") or data.get("token")
        if not token:
            raise AdapterAuthError("Liebherr auth response missing access token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._request("GET", "/devices")
        raw_devices = (
            payload if isinstance(payload, list) else payload.get("devices", [])
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices:
            native_id = str(raw.get("deviceId") or raw.get("id") or "")
            if not native_id:
                continue
            controls = await self._fetch_device_controls(native_id, raw)
            devices.append(self._normalize_device(native_id, raw, controls))
        return devices

    async def _fetch_device_controls(
        self, native_id: str, raw: dict[str, Any]
    ) -> list[dict[str, Any]]:
        if isinstance(raw.get("controls"), list):
            return raw["controls"]
        if isinstance(raw.get("zones"), list):
            return raw["zones"]
        try:
            data = await self._request("GET", f"/devices/{native_id}/controls")
            if isinstance(data, list):
                return data
            return data.get("controls", data.get("zones", []))
        except AdapterConnectionError:
            return []

    def _normalize_device(
        self,
        native_id: str,
        raw: dict[str, Any],
        controls: list[dict[str, Any]],
    ) -> ApplianceDevice:
        zones: list[dict[str, Any]] = []
        modes: dict[str, Any] = {}
        alerts: list[ApplianceAlert] = []
        door_open = False
        primary_current_temp: float | None = None
        primary_target_temp: float | None = None
        primary_min_temp: float | None = None
        primary_max_temp: float | None = None

        for ctrl in controls:
            ctrl_type = str(ctrl.get("type") or ctrl.get("zoneType") or "").lower()
            name = str(ctrl.get("name") or ctrl.get("zoneName") or ctrl_type or "Zone")
            if any(k in ctrl_type for k in ("fridge", "biofresh", "freezer", "wine", "zone", "ice")) or "temperature" in ctrl or "currentTemp" in ctrl:
                cur = ctrl.get("currentTemp", ctrl.get("temperature"))
                tgt = ctrl.get("targetTemp", ctrl.get("target"))
                z_min = ctrl.get("minTemp", ctrl.get("min"))
                z_max = ctrl.get("maxTemp", ctrl.get("max"))
                zone_info = {
                    "id": ctrl.get("zoneId") or ctrl.get("id") or name.lower(),
                    "name": name,
                    "type": ctrl_type or "fridge",
                    "current_temp": cur,
                    "target_temp": tgt,
                    "min_temp": z_min,
                    "max_temp": z_max,
                    "humidity": ctrl.get("humidity") or ctrl.get("humidityLevel"),
                    "unit": ctrl.get("unit", "C"),
                }
                for m in ("SuperCool", "SuperFrost", "HydroBreeze", "IceMaker", "BioFreshPlus", "MaxIce"):
                    if m in ctrl or m.lower() in ctrl:
                        val = ctrl.get(m, ctrl.get(m.lower()))
                        zone_info[m] = val
                        modes[m] = bool(val)
                zones.append(zone_info)
                if primary_current_temp is None and cur is not None:
                    primary_current_temp = float(cur)
                if primary_target_temp is None and tgt is not None:
                    primary_target_temp = float(tgt)
                    primary_min_temp = float(z_min) if z_min is not None else None
                    primary_max_temp = float(z_max) if z_max is not None else None

        # Extract device-level modes & alarms
        raw_modes = raw.get("modes") or {}
        for mode_name in LIEBHERR_MODES:
            if mode_name in raw_modes:
                modes[mode_name] = bool(raw_modes[mode_name])
            elif mode_name in raw:
                modes[mode_name] = bool(raw[mode_name])

        raw_alarms = raw.get("alarms") or {}
        if raw.get("doorOpen") or raw_alarms.get("door") or raw_alarms.get("doorOpen"):
            door_open = True
            alerts.append(
                self.build_alert("door_open", "warning", "Porte ouverte détectée")
            )
        if raw_alarms.get("overheat") or raw_alarms.get("temperature"):
            alerts.append(
                self.build_alert(
                    "overheat", "critical", "Alarme de surchauffe compartiment"
                )
            )
        if raw_alarms.get("tank") or raw_alarms.get("waterTankEmpty"):
            alerts.append(
                self.build_alert(
                    "tank_empty", "warning", "Réservoir d'eau vide (HydroBreeze/IceMaker)"
                )
            )
        if raw_alarms.get("powerFailure"):
            alerts.append(self.build_alert("power_failure", "critical", "Coupure secteur détectée"))
        if raw_alarms.get("filterReminder"):
            alerts.append(self.build_alert("filter_reminder", "warning", "Remplacement du filtre requis"))
        if raw_alarms.get("bottleTimerExpired"):
            alerts.append(self.build_alert("bottle_timer", "info", "BottleTimer terminé"))

        consumables: list[ConsumableItem] = []
        raw_cons = raw.get("consumables") or {}
        for c_src, c_key, c_label in (
            ("FreshAirFilter", "fresh_air_filter", "Filtre charbon FreshAir"),
            ("WaterFilter", "water_filter", "Filtre à eau InfinitySpring"),
        ):
            val = raw_cons.get(c_src, raw.get(c_src))
            if val is not None:
                consumables.append(self.build_consumable(c_key, c_label, int(val), resettable=True))

        child_lock_raw = raw.get("displayLock", raw.get("DisplayLock", raw.get("childLock")))
        child_lock = bool(child_lock_raw) if child_lock_raw is not None else None
        humidity = raw.get("humidity") or raw.get("humidityLevel")

        active_modes = [k for k, v in modes.items() if v]
        state = "error" if any(a.severity == "critical" for a in alerts) else "running"
        if raw.get("online") is False:
            state = "offline"

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or raw.get("deviceType") or "SmartDevice"),
            name=str(raw.get("name") or raw.get("nickname") or f"Liebherr {native_id}"),
            category=ApplianceCategory.REFRIGERATION,
            room=raw.get("room"),
            connection_mode="local" if self._is_local else "cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=", ".join(active_modes) if active_modes else "Normal",
            current_temp=primary_current_temp,
            target_temp=primary_target_temp,
            min_temp=primary_min_temp,
            max_temp=primary_max_temp,
            supports_power=True,
            is_on=not bool(modes.get("HolidayMode", False)),
            child_lock=child_lock,
            door_open=door_open,
            supported_programs=["Normal", "Eco", *LIEBHERR_MODES],
            supported_options={
                "mode": list(LIEBHERR_MODES),
                "holiday": ["true", "false"],
                "super_cool": ["true", "false"],
                "super_freeze": ["true", "false"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "zones": zones,
                "modes": modes,
                "humidity": humidity,
                "auto_door": raw.get("autoDoorMode"),
                "numeric_controls": {
                    "fridge_temp": {
                        "label": "Cible Réfrigérateur",
                        "value": int(round(primary_target_temp)) if primary_target_temp is not None else 4,
                        "min": int(primary_min_temp) if primary_min_temp is not None else 2,
                        "max": int(primary_max_temp) if primary_max_temp is not None else 9,
                        "step": 1,
                        "unit": "°C",
                    },
                    **(
                        {
                            "freezer_temp": {
                                "label": "Cible Congélateur",
                                "value": int(round(zones[1]["target_temp"]))
                                if zones[1].get("target_temp") is not None
                                else -18,
                                "min": -26,
                                "max": -15,
                                "step": 1,
                                "unit": "°C",
                            }
                        }
                        if len(zones) >= 2
                        else {}
                    ),
                },
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_SET_TEMPERATURE:
            zone_id = params.get("zone_id") or params.get("zoneId") or 1
            temp = params.get("temperature") or params.get("target_temp")
            await self._request(
                "POST",
                f"/devices/{appliance_id}/controls/{zone_id}",
                {"target": temp, "unit": params.get("unit", "C")},
            )
            return

        if command == CMD_SET_NUMERIC:
            ctrl = str(params.get("control", ""))
            val = float(params.get("value", 0))
            if ctrl == "fridge_temp":
                await self._request(
                    "POST",
                    f"/devices/{appliance_id}/controls/1",
                    {"target": max(2, min(9, int(round(val)))), "unit": "C"},
                )
                return
            if ctrl == "freezer_temp":
                await self._request(
                    "POST",
                    f"/devices/{appliance_id}/controls/2",
                    {"target": max(-26, min(-15, int(round(val)))), "unit": "C"},
                )
                return
            raise ValueError(f"Unsupported Liebherr numeric control: {ctrl}")

        if command == CMD_SET_CHILD_LOCK:
            await self._request(
                "POST",
                f"/devices/{appliance_id}/modes",
                {"mode": "DisplayLock", "enabled": bool(params.get("enabled", True))},
            )
            return

        if command == CMD_RESET_CONSUMABLE:
            await self._request(
                "POST",
                f"/devices/{appliance_id}/consumables/reset",
                {"consumable": params.get("key", "fresh_air_filter")},
            )
            return

        if command in (CMD_SET_OPTION, CMD_SET_PROGRAM):
            mode = params.get("option") or params.get("mode") or params.get("program")
            if str(mode).lower() == "holiday":
                mode = "HolidayMode"
            elif str(mode).lower() == "super_cool":
                mode = "SuperCool"
            elif str(mode).lower() == "super_freeze":
                mode = "SuperFrost"
            elif str(mode).lower() == "auto_door":
                mode = "AutoDoor"
            elif str(mode).lower() == "presentation_light":
                mode = "PresentationLight"
            elif str(mode).lower() == "bottle_timer":
                mode = "BottleTimer"
            val = params.get("value", True)
            enabled = str(val).lower() in ("true", "1", "on", "open") or val is True
            await self._request(
                "POST",
                f"/devices/{appliance_id}/modes",
                {"mode": mode, "enabled": enabled},
            )
            return

        if command in (CMD_POWER_ON, CMD_POWER_OFF):
            await self._request(
                "POST",
                f"/devices/{appliance_id}/power",
                {"on": command == CMD_POWER_ON},
            )
            return

        raise AdapterConnectionError(f"Unsupported Liebherr command: {command}")
