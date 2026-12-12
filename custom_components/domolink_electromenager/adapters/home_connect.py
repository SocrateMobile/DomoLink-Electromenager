"""Home Connect (Bosch / Siemens / Neff / Gaggenau) adapter."""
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
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

DEFAULT_API_BASE = "https://api.home-connect.com/api"
CHINA_API_BASE = "https://api.home-connect.cn/api"
OAUTH_TOKEN_URL = "https://api.home-connect.com/security/oauth/token"
WS_ENDPOINT = "wss://reu.sdws.homeconnectegw.com:443/ws"

_CATEGORY_MAP: dict[str, ApplianceCategory] = {
    "washer": ApplianceCategory.LAUNDRY,
    "dryer": ApplianceCategory.LAUNDRY,
    "washerdryer": ApplianceCategory.LAUNDRY,
    "dishwasher": ApplianceCategory.DISHWASHER,
    "oven": ApplianceCategory.COOKING,
    "hob": ApplianceCategory.COOKING,
    "cooktop": ApplianceCategory.COOKING,
    "hood": ApplianceCategory.COOKING,
    "microwave": ApplianceCategory.COOKING,
    "warmingdrawer": ApplianceCategory.COOKING,
    "fridgefreezer": ApplianceCategory.REFRIGERATION,
    "refrigerator": ApplianceCategory.REFRIGERATION,
    "freezer": ApplianceCategory.REFRIGERATION,
    "winecooler": ApplianceCategory.REFRIGERATION,
    "coffeemaker": ApplianceCategory.COFFEE,
}

_OP_STATE_MAP: dict[str, str] = {
    "inactive": "idle",
    "ready": "idle",
    "delayedstart": "delayed",
    "run": "running",
    "pause": "paused",
    "actionrequired": "paused",
    "finished": "finished",
    "error": "error",
    "aborting": "running",
}


class HomeConnectAdapter(BaseApplianceAdapter):
    """Adapter for Bosch / Siemens / Neff / Gaggenau Home Connect cloud & local API."""

    brand_key = "home_connect"
    display_name = "Home Connect"
    supports_local = True

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return f"{host}/api"
        if str(self.config.get(CONF_REGION, "eu")).lower() == "cn":
            return CHINA_API_BASE
        return DEFAULT_API_BASE

    def _headers(self) -> dict[str, str]:
        token = self.config.get(CONF_TOKEN, "")
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.bsh.sdk.v1+json",
            "Content-Type": "application/vnd.bsh.sdk.v1+json",
        }

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        allow_404: bool = False,
    ) -> dict[str, Any]:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else f"{self._base_url()}{path_or_url}"
        )
        req_headers = headers if headers is not None else self._headers()
        try:
            async with self.session.request(
                method,
                url,
                json=json_body,
                data=data,
                headers=req_headers,
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Home Connect authentication failed (HTTP {resp.status})"
                    )
                if allow_404 and resp.status == 404:
                    return {}
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Home Connect API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"data": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(
                f"Home Connect connection error: {err}"
            ) from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        token = self.config.get(CONF_TOKEN)
        if refresh_token:
            form: dict[str, Any] = {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            if self.config.get("client_id"):
                form["client_id"] = self.config["client_id"]
            if self.config.get("client_secret"):
                form["client_secret"] = self.config["client_secret"]
            payload = await self._request(
                "POST",
                OAUTH_TOKEN_URL,
                data=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            access_token = payload.get("access_token")
            if not access_token:
                raise AdapterAuthError("Home Connect OAuth2 refresh returned no access_token")
            self.config[CONF_TOKEN] = access_token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            return {
                CONF_TOKEN: self.config[CONF_TOKEN],
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
            }
        if not token:
            raise AdapterAuthError("Missing Home Connect OAuth2 token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        data = await self._request("GET", "/homeappliances")
        raw_appliances = data.get("data", {}).get("homeappliances", [])
        devices: list[ApplianceDevice] = []
        for raw in raw_appliances:
            ha_id = str(raw.get("haId", ""))
            if not ha_id:
                continue
            status_resp = await self._request(
                "GET", f"/homeappliances/{ha_id}/status", allow_404=True
            )
            prog_resp = await self._request(
                "GET", f"/homeappliances/{ha_id}/programs/active", allow_404=True
            )
            settings_resp = await self._request(
                "GET", f"/homeappliances/{ha_id}/settings", allow_404=True
            )
            devices.append(
                self.normalize_appliance(
                    raw,
                    status_items=status_resp.get("data", {}).get("status", []),
                    active_program=prog_resp.get("data", {}),
                    settings_items=settings_resp.get("data", {}).get("settings", []),
                )
            )
        return devices

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        status_items: list[dict[str, Any]] | None = None,
        active_program: dict[str, Any] | None = None,
        settings_items: list[dict[str, Any]] | None = None,
    ) -> ApplianceDevice:
        ha_id = str(raw.get("haId", ""))
        raw_type = str(raw.get("type", ""))
        category = _CATEGORY_MAP.get(
            raw_type.lower(), self.infer_category(raw_type)
        )
        status_map = {
            item["key"]: item.get("value")
            for item in (status_items or [])
            if "key" in item
        }
        settings_map = {
            item["key"]: item.get("value")
            for item in (settings_items or [])
            if "key" in item
        }
        options_list = (active_program or {}).get("options", [])
        options_map = {
            opt["key"]: opt.get("value")
            for opt in options_list
            if "key" in opt
        }

        op_state_raw = str(
            status_map.get("BSH.Common.Status.OperationState", "")
        ).split(".")[-1].lower()
        state = _OP_STATE_MAP.get(op_state_raw, self.normalize_state(op_state_raw))

        door_raw = str(status_map.get("BSH.Common.Status.DoorState", "")).split(".")[-1].lower()
        door_open: bool | None = None
        if door_raw == "open":
            door_open = True
        elif door_raw in ("closed", "locked"):
            door_open = False

        remote_active = status_map.get("BSH.Common.Status.RemoteControlActive")
        remote_start_allowed = status_map.get(
            "BSH.Common.Status.RemoteControlStartAllowed",
            status_map.get("BSH.Common.Status.RemoteStartAllowance"),
        )
        remote_start_ready: bool | None = None
        if remote_active is not None or remote_start_allowed is not None:
            remote_start_ready = bool(
                (True if remote_active is None else remote_active)
                and (True if remote_start_allowed is None else remote_start_allowed)
            )

        power_raw = str(settings_map.get("BSH.Common.Setting.PowerState", "")).split(".")[-1].lower()
        is_on: bool | None = None
        if power_raw == "on":
            is_on = True
        elif power_raw in ("off", "standby"):
            is_on = False

        child_lock = settings_map.get("BSH.Common.Setting.ChildLock")
        prog_key = (active_program or {}).get("key")
        program_name = (
            (active_program or {}).get("name")
            or (prog_key.split(".")[-1] if isinstance(prog_key, str) and prog_key else None)
        )

        remaining_s = self._as_int(options_map.get("BSH.Common.Option.RemainingProgramTime"))
        elapsed_s = self._as_int(options_map.get("BSH.Common.Option.ElapsedProgramTime"))
        delay_s = self._as_int(options_map.get("BSH.Common.Option.StartInRelative"))
        progress = self._as_int(options_map.get("BSH.Common.Option.ProgramProgress"))

        target_temp, current_temp, spin_speed, dryness_level = self._extract_domain_options(
            category, options_map, status_map, settings_map
        )
        consumables, alerts = self._extract_consumables_and_alerts(
            category, status_map, options_map, settings_map
        )

        connection_mode = (
            "local"
            if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST)
            else "cloud_ws"
        )
        return ApplianceDevice(
            uid=self.make_uid(ha_id),
            entry_id=self.entry_id,
            native_id=ha_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("vib") or raw.get("enumber") or raw_type),
            name=str(raw.get("name") or raw_type or ha_id),
            category=category,
            connection_mode=connection_mode,
            online=bool(raw.get("connected", True)),
            state=state if raw.get("connected", True) else "offline",
            program_name=program_name,
            progress_pct=progress,
            remaining_seconds=remaining_s,
            elapsed_seconds=elapsed_s,
            delay_start_seconds=delay_s,
            target_temp=target_temp,
            current_temp=current_temp,
            spin_speed=spin_speed,
            dryness_level=dryness_level,
            supports_power="BSH.Common.Setting.PowerState" in settings_map,
            is_on=is_on,
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start="BSH.Common.Option.StartInRelative" in options_map
            or category in (ApplianceCategory.LAUNDRY, ApplianceCategory.DISHWASHER),
            remote_start_ready=remote_start_ready,
            child_lock=bool(child_lock) if child_lock is not None else None,
            door_open=door_open,
            consumables=consumables,
            alerts=alerts,
            extra={
                "brand_oem": raw.get("brand"),
                "ws_endpoint": WS_ENDPOINT,
                "status": status_map,
                "settings": settings_map,
            },
        )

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

    def _extract_domain_options(
        self,
        category: ApplianceCategory,
        options: dict[str, Any],
        status: dict[str, Any],
        settings: dict[str, Any],
    ) -> tuple[float | None, float | None, str | None, str | None]:
        target_temp: float | None = None
        current_temp: float | None = None
        spin_speed: str | None = None
        dryness_level: str | None = None

        if category == ApplianceCategory.LAUNDRY:
            raw_temp = options.get("LaundryCare.Washer.Option.Temperature")
            if isinstance(raw_temp, (int, float)):
                target_temp = float(raw_temp)
            elif isinstance(raw_temp, str):
                digits = "".join(c for c in raw_temp.split(".")[-1] if c.isdigit())
                if digits:
                    target_temp = float(digits)
            raw_spin = options.get("LaundryCare.Washer.Option.SpinSpeed")
            if raw_spin is not None:
                spin_speed = str(raw_spin).split(".")[-1]
            raw_dry = options.get("LaundryCare.Dryer.Option.DryingTarget")
            if raw_dry is not None:
                dryness_level = str(raw_dry).split(".")[-1]
        elif category == ApplianceCategory.COOKING:
            target_temp = self._as_float(
                options.get("Cooking.Oven.Option.SetpointTemperature")
            )
            current_temp = self._as_float(
                status.get("Cooking.Oven.Status.CurrentCavityTemperature")
            )
        elif category == ApplianceCategory.REFRIGERATION:
            target_temp = self._as_float(
                settings.get("Refrigeration.FridgeFreezer.Setting.SetpointTemperatureRefrigerator")
            )
            current_temp = self._as_float(
                status.get("Refrigeration.FridgeFreezer.Status.CurrentTemperatureRefrigerator")
            )
        return target_temp, current_temp, spin_speed, dryness_level

    def _extract_consumables_and_alerts(
        self,
        category: ApplianceCategory,
        status: dict[str, Any],
        options: dict[str, Any],
        settings: dict[str, Any],
    ) -> tuple[list[ConsumableItem], list[ApplianceAlert]]:
        consumables: list[ConsumableItem] = []
        alerts: list[ApplianceAlert] = []

        if category == ApplianceCategory.LAUNDRY:
            for idx in ("1", "2"):
                level = status.get(f"LaundryCare.Washer.Status.IDos{idx}Level")
                if level is not None:
                    consumables.append(
                        self.build_consumable(f"idos_{idx}", f"i-Dos {idx}", int(level))
                    )
        elif category == ApplianceCategory.DISHWASHER:
            if status.get("Dishcare.Dishwasher.Status.RinseAidLack") is True:
                consumables.append(self.build_consumable("rinse_aid", "Liquide de rinçage", 5))
                alerts.append(self.build_alert("rinse_aid_lack", "warning", "Liquide de rinçage bas"))
            if status.get("Dishcare.Dishwasher.Status.SaltLack") is True:
                consumables.append(self.build_consumable("salt", "Sel régénérant", 5))
                alerts.append(self.build_alert("salt_lack", "warning", "Sel régénérant bas"))
        elif category == ApplianceCategory.COFFEE:
            if status.get("ConsumerProducts.CoffeeMaker.Status.WaterTankEmpty") is True:
                alerts.append(self.build_alert("water_tank_empty", "warning", "Réservoir d'eau vide"))
            if status.get("ConsumerProducts.CoffeeMaker.Status.BeanContainerEmpty") is True:
                alerts.append(self.build_alert("bean_empty", "warning", "Bac à grains vide"))
            if status.get("ConsumerProducts.CoffeeMaker.Status.DripTrayFull") is True:
                alerts.append(self.build_alert("drip_tray_full", "warning", "Bac d'égouttage plein"))
        elif category == ApplianceCategory.REFRIGERATION:
            wf = settings.get("Refrigeration.Common.Setting.WaterFilterUsageTime")
            if wf is not None:
                consumables.append(self.build_consumable("water_filter", "Filtre à eau", int(wf), resettable=True))

        return consumables, alerts

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START:
            if "program" in params:
                await self._request(
                    "PUT",
                    f"/homeappliances/{appliance_id}/programs/active",
                    json_body={"data": {"key": params["program"], "options": params.get("options", [])}},
                )
            else:
                await self._request(
                    "PUT",
                    f"/homeappliances/{appliance_id}/commands/BSH.Common.Command.ResumeProgram",
                    json_body={"data": {"key": "BSH.Common.Command.ResumeProgram", "value": True}},
                )
        elif command == CMD_PAUSE:
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/commands/BSH.Common.Command.PauseProgram",
                json_body={"data": {"key": "BSH.Common.Command.PauseProgram", "value": True}},
            )
        elif command == CMD_STOP:
            await self._request(
                "DELETE",
                f"/homeappliances/{appliance_id}/programs/active",
            )
        elif command in (CMD_POWER_ON, CMD_POWER_OFF):
            state_val = (
                "BSH.Common.EnumType.PowerState.On"
                if command == CMD_POWER_ON
                else "BSH.Common.EnumType.PowerState.Off"
            )
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/settings/BSH.Common.Setting.PowerState",
                json_body={"data": {"key": "BSH.Common.Setting.PowerState", "value": state_val}},
            )
        elif command == CMD_SET_PROGRAM:
            prog_key = params.get("program")
            if not prog_key:
                raise ValueError("Missing 'program' parameter")
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active",
                json_body={"data": {"key": prog_key, "options": params.get("options", [])}},
            )
        elif command == CMD_SET_TEMPERATURE:
            key = params.get("key", "Cooking.Oven.Option.SetpointTemperature")
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active/options/{key}",
                json_body={"data": {"key": key, "value": params.get("temperature")}},
            )
        elif command == CMD_SET_DELAY_START:
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active/options/BSH.Common.Option.StartInRelative",
                json_body={
                    "data": {
                        "key": "BSH.Common.Option.StartInRelative",
                        "value": int(params.get("seconds", 0)),
                    }
                },
            )
        elif command == CMD_SET_CHILD_LOCK:
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/settings/BSH.Common.Setting.ChildLock",
                json_body={
                    "data": {
                        "key": "BSH.Common.Setting.ChildLock",
                        "value": bool(params.get("enabled", True)),
                    }
                },
            )
        elif command == CMD_SET_OPTION:
            key = params.get("key")
            if not key:
                raise ValueError("Missing 'key' parameter")
            await self._request(
                "PUT",
                f"/homeappliances/{appliance_id}/programs/active/options/{key}",
                json_body={"data": {"key": key, "value": params.get("value")}},
            )
        else:
            raise ValueError(f"Unsupported Home Connect command: {command}")
