"""Thermomix Cookidoo adapter (tmmobile.vorwerk-digital.com / cmobile.cookidoo.de)."""
from __future__ import annotations

from typing import Any

import aiohttp

from ..const import (
    CMD_PAUSE,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
    CONF_PASSWORD,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

VORWERK_AUTH_URL = "https://tmmobile.vorwerk-digital.com/ciam/auth/token"
COOKIDOO_API_HOSTS = {
    "de": "https://cmobile.cookidoo.de",
    "fr": "https://cmobile.cookidoo.fr",
    "eu": "https://cmobile.cookidoo.de",
    "us": "https://cmobile.cookidoo.com",
}


class CookidooAdapter(BaseApplianceAdapter):
    """Adapter for Vorwerk Thermomix TM5 / TM6 / TM7 via Cookidoo."""

    brand_key = "cookidoo"
    display_name = "Thermomix"
    supports_local = False

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(session, config, entry_id)
        self._token: str | None = config.get(CONF_TOKEN)
        region = str(config.get(CONF_REGION) or "eu").lower()
        self._api_base = COOKIDOO_API_HOSTS.get(region, COOKIDOO_API_HOSTS["eu"])

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token or ''}",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        url: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Cookidoo authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Cookidoo API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Cookidoo connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token:
            return None

        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError("Cookidoo requires username and password or token")

        try:
            async with self.session.post(
                VORWERK_AUTH_URL,
                data={
                    "grant_type": "password",
                    "username": username,
                    "password": password,
                },
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Cookidoo credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"Cookidoo auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Cookidoo auth error: {err}") from err

        token = data.get("access_token") or data.get("token")
        if not token:
            raise AdapterAuthError("Cookidoo auth response missing access_token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        devices_payload = await self._request(
            "GET", f"{self._api_base}/api/v1/devices"
        )
        raw_devices = (
            devices_payload
            if isinstance(devices_payload, list)
            else devices_payload.get("devices", [])
        )
        myweek_summary = await self._fetch_myweek()

        devices: list[ApplianceDevice] = []
        for raw in raw_devices:
            native_id = str(raw.get("deviceId") or raw.get("id") or "")
            if not native_id:
                continue
            cc = raw.get("cookingCenter") or raw.get("cooking_center") or {}
            if not cc:
                try:
                    cc = await self._request(
                        "GET",
                        f"{self._api_base}/api/v1/devices/{native_id}/cooking-center",
                    )
                except AdapterConnectionError:
                    cc = {}
            devices.append(self._normalize_device(native_id, raw, cc, myweek_summary))
        return devices

    async def _fetch_myweek(self) -> list[dict[str, Any]]:
        try:
            data = await self._request("GET", f"{self._api_base}/api/v1/myweek")
            days = data.get("days", data) if isinstance(data, dict) else data
            if not isinstance(days, list):
                return []
            summary: list[dict[str, Any]] = []
            for entry in days:
                summary.append(
                    {
                        "date": entry.get("date"),
                        "recipes": [
                            r.get("title") or r.get("name")
                            for r in entry.get("recipes", [])
                        ],
                    }
                )
            return summary
        except AdapterConnectionError:
            return []

    def _normalize_device(
        self,
        native_id: str,
        raw: dict[str, Any],
        cc: dict[str, Any],
        myweek_summary: list[dict[str, Any]],
    ) -> ApplianceDevice:
        model = str(raw.get("model") or raw.get("deviceType") or "TM6").upper()
        if model not in ("TM5", "TM6", "TM7"):
            for candidate in ("TM7", "TM6", "TM5"):
                if candidate in model:
                    model = candidate
                    break

        state = self.normalize_state(cc.get("state") or raw.get("state"))
        step = cc.get("step")
        total_steps = cc.get("totalSteps")
        timer_sec = cc.get("remainingSeconds", cc.get("timer"))
        target_temp = cc.get("targetTemp", cc.get("temperature"))
        current_temp = cc.get("currentTemp")
        speed = cc.get("speed")
        recipe_name = cc.get("recipeName") or cc.get("recipe")

        sensor_blk = cc.get("sensor") or raw.get("sensor") or {}
        core_temp = sensor_blk.get("coreTemp") if isinstance(sensor_blk, dict) else None
        core_target = sensor_blk.get("targetCoreTemp") if isinstance(sensor_blk, dict) else None
        probe_battery = sensor_blk.get("batteryPct") if isinstance(sensor_blk, dict) else None

        alerts: list[ApplianceAlert] = []
        if cc.get("lidUnlocked"):
            alerts.append(self.build_alert("lid_unlocked", "warning", "Couvercle non verrouillé"))
        if cc.get("overheat"):
            alerts.append(self.build_alert("overheat", "critical", "Surchauffe détectée"))
        if cc.get("motorOverload"):
            alerts.append(self.build_alert("motor_overload", "critical", "Surcharge moteur"))
        if probe_battery is not None and int(probe_battery) <= 15:
            alerts.append(self.build_alert("sensor_low_battery", "warning", "Batterie Thermomix Sensor faible"))

        progress_pct: int | None = None
        if isinstance(step, int) and isinstance(total_steps, int) and total_steps > 0:
            progress_pct = max(0, min(100, int((step / total_steps) * 100)))

        cooking_center_extra = {
            "active": bool(cc.get("active", state == "running")),
            "recipe": recipe_name,
            "step": step,
            "total_steps": total_steps,
            "step_instruction": cc.get("stepInstruction"),
            "timer_seconds": timer_sec,
            "target_temp": target_temp,
            "current_temp": current_temp,
            "speed": speed,
            "blade_direction": cc.get("bladeDirection"),
            "scale_weight_g": cc.get("scaleWeightG"),
            "friend_connected": cc.get("friendConnected"),
            "friend_state": cc.get("friendState"),
        }

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=model,
            name=str(raw.get("name") or f"Thermomix {model}"),
            category=ApplianceCategory.COOKING,
            room=raw.get("room") or "Cuisine",
            connection_mode="cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=recipe_name,
            program_phase=f"Étape {step}/{total_steps}"
            if step and total_steps
            else None,
            progress_pct=progress_pct,
            remaining_seconds=int(timer_sec) if timer_sec is not None else None,
            target_temp=float(target_temp) if target_temp is not None else None,
            current_temp=float(current_temp) if current_temp is not None else None,
            min_temp=37.0,
            max_temp=160.0 if model in ("TM6", "TM7") else 120.0,
            spin_speed=str(speed) if speed is not None else None,
            supports_start_pause=model in ("TM6", "TM7"),
            supports_stop=True,
            supported_programs=[
                "Manual",
                "Dough",
                "Turbo",
                "Pre-clean",
                "Kettle",
                "Blend",
                "Sous-vide",
                "Slow Cook",
                "Fermentation",
                "Rice Cooker",
                "Thickening",
                "Egg Boiler",
                "Warm Up",
                "Peeler",
                "Grating",
                "Slicing",
                "Browning",
                "Open Cooking",
                "Steaming",
            ],
            supported_options={
                "speed": ["Soft", "0.5", "1", "1.5", "2", "2.5", "3", "3.5", "4", "4.5", "5", "6", "7", "8", "9", "10", "Turbo"],
                "blade_direction": ["clockwise", "reverse"],
                "varoma": ["off", "on"],
            },
            alerts=alerts,
            extra={
                "model_generation": model,
                "core_temp": float(core_temp) if core_temp is not None else None,
                "core_target_temp": float(core_target) if core_target is not None else None,
                "probe_battery_pct": probe_battery,
                "cooking_center": cooking_center_extra,
                "myweek": myweek_summary,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        endpoint = f"{self._api_base}/api/v1/devices/{appliance_id}/cooking-center/command"
        if command in (CMD_START, CMD_PAUSE, CMD_STOP):
            await self._request("POST", endpoint, {"action": command})
            return
        if command == CMD_SET_TEMPERATURE:
            await self._request(
                "POST",
                endpoint,
                {"action": "set_temp", "temperature": params.get("temperature")},
            )
            return
        if command == CMD_SET_OPTION:
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                await self._request(
                    "POST",
                    endpoint,
                    {"action": "set_option", opt: val},
                )
            else:
                await self._request(
                    "POST",
                    endpoint,
                    {
                        "action": "set_option",
                        "speed": params.get("speed"),
                        "timer": params.get("timer"),
                    },
                )
            return
        if command == CMD_SET_PROGRAM:
            await self._request(
                "POST",
                endpoint,
                {"action": "start_recipe", "recipeId": params.get("program")},
            )
            return
        raise AdapterConnectionError(f"Unsupported Cookidoo command: {command}")
