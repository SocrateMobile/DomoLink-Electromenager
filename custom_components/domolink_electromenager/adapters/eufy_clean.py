"""eufy Clean adapter (Anker AIoT / Tuya DPS mapping)."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_DRY_MOP,
    CMD_DOCK_EMPTY,
    CMD_DOCK_RETURN,
    CMD_DOCK_WASH_MOP,
    CMD_PAUSE,
    CMD_RESET_CONSUMABLE,
    CMD_SET_CHILD_LOCK,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

EUFY_AIOT_URL = "https://aiot-api-eu.eufylife.com/v1"

# Standard Tuya DPS mapping for eufy Clean robots (X10 Pro Omni / S1 Pro / Mach)
TUYA_DPS_MAP = {
    "1": "power",
    "2": "play_pause",
    "3": "direction",
    "5": "work_mode",
    "15": "work_status",
    "101": "suction",
    "102": "go_home",
    "103": "find_robot",
    "104": "battery",
    "106": "error_code",
    "109": "boost_iq",
    "111": "water_level",
    "114": "do_not_disturb",
    "115": "cleaning_time",
    "116": "cleaning_area",
    "120": "child_lock",
    "150": "DeepCleanAlongWall",
    "151": "G40AutoDustCollection",
    "152": "MoppingMapEdit",
    "153": "mop_pressure",
    "154": "wash_frequency",
    "155": "dry_mode",
    "156": "ozone_sterilization",
    "157": "clean_water_pct",
    "158": "dirty_water_pct",
    "160": "ai_see_obstacle",
}

_EUFY_OPT_TO_DPS = {
    "suction": "101",
    "boost_iq": "109",
    "water_level": "111",
    "do_not_disturb": "114",
    "DeepCleanAlongWall": "150",
    "mop_pressure": "153",
    "wash_frequency": "154",
    "dry_mode": "155",
    "ozone_sterilization": "156",
}


class EufyCleanAdapter(BaseApplianceAdapter):
    """Adapter for eufy Clean robot vacuums (Anker AIoT + Tuya DPS)."""

    brand_key = "eufy_clean"
    display_name = "eufy Clean"
    supports_local = True

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(session, config, entry_id)
        self._token: str | None = config.get(CONF_TOKEN)
        self._host: str | None = config.get(CONF_HOST)
        self._port: int = int(config.get(CONF_PORT) or 6668)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._local_key)
        )

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._local_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token or ''}",
            "Accept": "application/json",
        }

    async def _cloud_request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{EUFY_AIOT_URL}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"eufy Clean authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"eufy Clean API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"eufy Clean connection error: {err}") from err

    async def _local_tuya_send(self, dps: dict[str, Any]) -> None:
        if not self._host:
            raise AdapterConnectionError("eufy Clean local host missing")
        try:
            _, writer = await asyncio.open_connection(self._host, self._port)
            writer.write(json.dumps({"dps": dps}).encode("utf-8"))
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except (OSError, TimeoutError) as err:
            raise AdapterConnectionError(f"eufy Clean local Tuya error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token or self._is_local:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError(
                "eufy Clean requires username and password or token"
            )

        try:
            async with self.session.post(
                f"{EUFY_AIOT_URL}/auth/login",
                json={"email": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid eufy Clean credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"eufy Clean auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"eufy Clean auth error: {err}") from err

        token = (data.get("data") or {}).get("token") or data.get("token")
        if not token:
            raise AdapterAuthError("eufy Clean auth response missing token")
        self._token = token
        return {CONF_TOKEN: token}

    @staticmethod
    def map_tuya_dps(dps: dict[str, Any]) -> dict[str, Any]:
        """Map Tuya numeric DPS keys to named eufy Clean properties."""
        return {
            TUYA_DPS_MAP.get(str(k), str(k)): v for k, v in dps.items()
        }

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._cloud_request("GET", "/devices")
        raw_devices = (
            payload.get("devices", payload.get("data", []))
            if isinstance(payload, dict)
            else payload
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices or []:
            native_id = str(raw.get("device_sn") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw))
        return devices

    def _normalize_device(self, native_id: str, raw: dict[str, Any]) -> ApplianceDevice:
        mapped_dps = self.map_tuya_dps(raw.get("dps") or {})
        state = self.normalize_state(
            mapped_dps.get("work_status") or raw.get("state")
        )

        acc = raw.get("accessories") or {}
        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "rolling_brush",
                "Brosse rotative",
                int(acc.get("rolling_brush", 100)),
                True,
            ),
            self.build_consumable(
                "side_brush",
                "Brosse latérale",
                int(acc.get("side_brush", 100)),
                True,
            ),
            self.build_consumable(
                "filter",
                "Filtre",
                int(acc.get("filter", 100)),
                True,
            ),
            self.build_consumable(
                "mop_pad",
                "Serpillière",
                int(acc.get("mop_pad", 100)),
                True,
            ),
        ]
        for opt_k, c_label in (
            ("sensors", "Capteurs"),
            ("brush_guard", "Protection brosse"),
            ("dust_bag", "Sac à poussière"),
            ("cleaning_solution", "Solution nettoyante"),
            ("dirty_water_filter", "Filtre eau sale"),
        ):
            if opt_k in acc:
                consumables.append(self.build_consumable(opt_k, c_label, int(acc[opt_k]), True))

        alerts: list[ApplianceAlert] = []
        err = mapped_dps.get("error_code")
        if err and int(err) != 0:
            alerts.append(
                self.build_alert(
                    f"eufy_err_{err}", "warning", f"Erreur eufy Clean (code {err})"
                )
            )
        clean_water = mapped_dps.get("clean_water_pct")
        if clean_water is not None and int(clean_water) <= 10:
            alerts.append(self.build_alert("clean_water_empty", "warning", "Réservoir d'eau propre bas"))
        dirty_water = mapped_dps.get("dirty_water_pct")
        if dirty_water is not None and int(dirty_water) >= 90:
            alerts.append(self.build_alert("dirty_water_full", "warning", "Réservoir d'eau sale plein"))

        rooms = mapped_dps.get("MoppingMapEdit") or raw.get("rooms") or []
        bat = mapped_dps.get("battery")
        suction = str(mapped_dps.get("suction") or "Standard")
        clean_time = mapped_dps.get("cleaning_time")
        clean_area = mapped_dps.get("cleaning_area")
        child_lock_raw = mapped_dps.get("child_lock")

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("product_model") or raw.get("model") or "eufy Clean"),
            name=str(raw.get("device_name") or raw.get("name") or f"eufy {native_id}"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="local" if self._is_local else "cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=suction,
            elapsed_seconds=int(clean_time) * 60 if clean_time is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(child_lock_raw) if child_lock_raw is not None else None,
            supported_programs=["Auto", "Room", "Zone", "Spot"],
            supported_options={
                "suction": ["Quiet", "Standard", "Turbo", "Max"],
                "water_level": ["Low", "Medium", "High"],
                "mop_pressure": ["Standard", "Deep"],
                "dry_mode": ["Standard", "Quick"],
                "boost_iq": ["on", "off"],
                "DeepCleanAlongWall": ["on", "off"],
                "ozone_sterilization": ["on", "off"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery": bat,
                "battery_pct": bat,
                "cleaned_area_m2": clean_area,
                "suction": suction,
                "water_level": mapped_dps.get("water_level"),
                "boost_iq": mapped_dps.get("boost_iq"),
                "ozone_sterilization": mapped_dps.get("ozone_sterilization"),
                "rooms": rooms,
                "DeepCleanAlongWall": bool(mapped_dps.get("DeepCleanAlongWall", False)),
                "supports_auto_empty": True,
                "supports_mop_wash": True,
                "supports_mop_dry": True,
                "dock": {
                    "G40AutoDustCollection": mapped_dps.get("G40AutoDustCollection"),
                    "clean_water_pct": clean_water,
                    "dirty_water_pct": dirty_water,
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
        if command == CMD_START:
            if params.get("rooms") or params.get("segments"):
                dps: dict[str, Any] = {"5": "select_room", "152": params.get("rooms") or params.get("segments")}
            else:
                dps = {"2": True, "5": "auto"}
        elif command == CMD_PAUSE:
            dps = {"2": False}
        elif command == CMD_STOP:
            dps = {"1": False}
        elif command == CMD_DOCK_RETURN:
            dps = {"5": "chargego"}
        elif command == CMD_DOCK_EMPTY:
            dps = {"151": "collect_dust"}
        elif command in (CMD_DOCK_WASH_MOP, CMD_DOCK_DRY_MOP):
            dps = {"152": command}
        elif command == CMD_SET_PROGRAM:
            dps = {"5": "select_room", "152": params.get("rooms", [])}
        elif command == CMD_SET_CHILD_LOCK:
            dps = {"120": bool(params.get("enabled", True))}
        elif command == CMD_SET_OPTION:
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                if opt in ("boost_iq", "DeepCleanAlongWall", "ozone_sterilization", "do_not_disturb"):
                    val = str(val).lower() in ("on", "true", "1") or val is True
                dps = {_EUFY_OPT_TO_DPS.get(opt, opt): val}
            else:
                dps = dict(params)
        elif command == CMD_RESET_CONSUMABLE:
            dps = {"reset_consumable": params.get("key", "rolling_brush")}
        else:
            raise AdapterConnectionError(f"Unsupported eufy Clean command: {command}")

        if self._is_local:
            await self._local_tuya_send(dps)
            return

        await self._cloud_request(
            "POST", f"/devices/{appliance_id}/dps", {"dps": dps}
        )
