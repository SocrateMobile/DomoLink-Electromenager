"""Narwal adapter (app.narwal.com / Aliyun IoT)."""
from __future__ import annotations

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
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

NARWAL_CLOUD_URL = "https://app.narwal.com/api/v1"


class NarwalAdapter(BaseApplianceAdapter):
    """Adapter for Narwal Freo / J-series robot vacuums & mops."""

    brand_key = "narwal"
    display_name = "Narwal"
    supports_local = False

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(session, config, entry_id)
        self._token: str | None = config.get(CONF_TOKEN)

    def _headers(self) -> dict[str, str]:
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
        url = f"{NARWAL_CLOUD_URL}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Narwal authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Narwal API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Narwal connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError("Narwal requires username and password or token")

        try:
            async with self.session.post(
                f"{NARWAL_CLOUD_URL}/auth/login",
                json={"account": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Narwal credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Narwal auth failed ({resp.status})")
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Narwal auth error: {err}") from err

        token = (data.get("data") or {}).get("token") or data.get("token")
        if not token:
            raise AdapterAuthError("Narwal auth response missing token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._request("GET", "/devices")
        raw_devices = (
            payload.get("devices", payload.get("data", []))
            if isinstance(payload, dict)
            else payload
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices or []:
            native_id = str(raw.get("iotId") or raw.get("deviceId") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw))
        return devices

    def _normalize_device(self, native_id: str, raw: dict[str, Any]) -> ApplianceDevice:
        status = raw.get("status") or {}
        state = self.normalize_state(status.get("state") or raw.get("state"))
        station = status.get("station_panel") or {}

        alerts: list[ApplianceAlert] = []
        if station.get("clean_water_tank") == "empty":
            alerts.append(
                self.build_alert("clean_water_empty", "warning", "Réservoir eau propre vide")
            )
        if station.get("dirty_water_tank") == "full":
            alerts.append(
                self.build_alert("dirty_water_full", "warning", "Réservoir eau sale plein")
            )
        if station.get("detergent_empty"):
            alerts.append(self.build_alert("detergent_empty", "warning", "Détergent Narwal vide"))
        if station.get("dust_bag_full"):
            alerts.append(self.build_alert("dust_bag_full", "warning", "Sac à poussière plein"))

        cons = status.get("consumables") or {}
        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "cleaning_tray",
                "Bac de nettoyage",
                int(cons.get("cleaning_tray", 100)),
                True,
            ),
            self.build_consumable(
                "caster",
                "Roulette avant",
                int(cons.get("caster", 100)),
                True,
            ),
            self.build_consumable(
                "main_brush",
                "Brosse principale",
                int(cons.get("main_brush", 100)),
                True,
            ),
            self.build_consumable(
                "side_brush",
                "Brosses latérales",
                int(cons.get("side_brush", 100)),
                True,
            ),
            self.build_consumable(
                "filter",
                "Filtre",
                int(cons.get("filter", 100)),
                True,
            ),
        ]
        for c_src, c_label in (
            ("mop_pad", "Patins serpillière"),
            ("detergent", "Cartouche détergent"),
            ("dust_bag", "Sac à poussière"),
            ("baseboard_rag", "Lingette plinthes"),
        ):
            if c_src in cons:
                consumables.append(self.build_consumable(c_src, c_label, int(cons[c_src]), True))

        bat = status.get("battery")
        suction = status.get("suction_level")
        child_lock_raw = station.get("child_lock", status.get("station_child_lock"))

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or "Narwal Freo"),
            name=str(raw.get("name") or f"Narwal {native_id}"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="cloud_mqtt",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=str(status.get("clean_mode") or "vacuum_and_mop"),
            elapsed_seconds=int(status["clean_time"]) if status.get("clean_time") is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(child_lock_raw) if child_lock_raw is not None else None,
            supported_programs=[
                "vacuum",
                "mop",
                "vacuum_and_mop",
                "vacuum_then_mop",
                "freo_mind",
            ],
            supported_options={
                "suction": ["quiet", "normal", "strong", "super_strong", "max"],
                "suction_level": ["quiet", "normal", "strong", "super_strong", "max"],
                "mop_humidity": ["dry", "normal", "wet"],
                "mop_downforce": ["7N", "12N", "auto"],
                "carpet_strategy": ["lift_mop", "avoid", "boost_suction", "cross"],
                "edge_swing": ["on", "off"],
                "baseboard_cleaning": ["on", "off"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery": bat,
                "battery_pct": bat,
                "cleaned_area_m2": status.get("clean_area"),
                "suction": suction,
                "suction_level": suction,
                "dirt_sense_level": status.get("dirt_sense_level"),
                "edge_swing": status.get("edge_swing"),
                "hot_water_wash_temp": station.get("hot_water_wash_temp"),
                "rooms": raw.get("rooms", []),
                "supports_auto_empty": True,
                "supports_mop_wash": True,
                "supports_mop_dry": True,
                "station_panel": station,
                "dock": station,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START and (params.get("rooms") or params.get("segments")):
            cmd_key = "clean_rooms"
        else:
            cmd_map = {
                CMD_START: "start_clean",
                CMD_PAUSE: "pause_clean",
                CMD_STOP: "stop_clean",
                CMD_DOCK_RETURN: "return_to_base",
                CMD_DOCK_EMPTY: "auto_empty",
                CMD_DOCK_WASH_MOP: "wash_mop",
                CMD_DOCK_DRY_MOP: "dry_mop",
                CMD_SET_PROGRAM: "clean_rooms",
                CMD_SET_OPTION: "set_option",
                CMD_SET_CHILD_LOCK: "set_child_lock",
                CMD_RESET_CONSUMABLE: "reset_consumable",
            }
            if command not in cmd_map:
                raise AdapterConnectionError(f"Unsupported Narwal command: {command}")
            cmd_key = cmd_map[command]

        await self._request(
            "POST",
            f"/devices/{appliance_id}/command",
            {"action": cmd_key, "params": params},
        )
