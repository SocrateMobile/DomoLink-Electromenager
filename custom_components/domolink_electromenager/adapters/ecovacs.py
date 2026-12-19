"""ECOVACS HOME adapter (api-app.ww.ecouser.net / mq*.ecouser.net)."""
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
    CONF_REGION,
    CONF_TOKEN,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

ECOVACS_REST_URL = "https://api-app.ww.ecouser.net/api/pim/product/getProductIotMap"
ECOVACS_AUTH_URL = "https://gl-eu-openapi.ecovacs.com/v1/private/auth/login"


class EcovacsAdapter(BaseApplianceAdapter):
    """Adapter for ECOVACS Deebot & Winbot robots."""

    brand_key = "ecovacs"
    display_name = "ECOVACS"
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
        self._mq_host = f"mq-{region}.ecouser.net"
        self._api_base = f"https://gl-{region}-api.ecovacs.com/v1"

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
        url = f"{self._api_base}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"ECOVACS authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"ECOVACS API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"ECOVACS connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError("ECOVACS requires username and password or token")

        try:
            async with self.session.post(
                ECOVACS_AUTH_URL,
                json={"account": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid ECOVACS credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"ECOVACS auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"ECOVACS auth error: {err}") from err

        token = (data.get("data") or {}).get("accessToken") or data.get("token")
        if not token:
            raise AdapterAuthError("ECOVACS auth response missing accessToken")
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
            native_id = str(raw.get("did") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw))
        return devices

    def _normalize_device(self, native_id: str, raw: dict[str, Any]) -> ApplianceDevice:
        status = raw.get("status") or {}
        model_str = str(raw.get("deviceName") or raw.get("model") or "Deebot")
        category = (
            ApplianceCategory.AIR_TREATMENT
            if "airbot" in model_str.lower()
            else ApplianceCategory.ROBOT_VACUUM
        )
        state = self.normalize_state(status.get("state") or raw.get("state"))

        station = status.get("station") or {}
        clean_tank = station.get("CLEANWATER_TANK", status.get("clean_water_tank", "ok"))
        dirty_tank = station.get("DIRTYWATER_TANK", status.get("dirty_water_tank", "ok"))
        dustbag = station.get("DUSTBAG", status.get("dustbag", "ok"))

        alerts: list[ApplianceAlert] = []
        if str(clean_tank).lower() in ("empty", "missing", "0"):
            alerts.append(
                self.build_alert(
                    "CLEANWATER_TANK", "warning", "Réservoir d'eau propre vide"
                )
            )
        if str(dirty_tank).lower() in ("full", "missing", "0"):
            alerts.append(
                self.build_alert(
                    "DIRTYWATER_TANK", "warning", "Réservoir d'eau sale plein"
                )
            )
        if str(dustbag).lower() in ("full", "missing", "0"):
            alerts.append(
                self.build_alert("DUSTBAG", "warning", "Sac à poussière station plein")
            )

        aivi = status.get("aivi") or {}
        if aivi.get("obstacle_detected") or status.get("aivi_obstacle"):
            alerts.append(
                self.build_alert(
                    "aivi_obstacle",
                    "info",
                    f"Obstacle AIVI détecté : {aivi.get('label', 'objet')}",
                )
            )
        if station.get("cleaning_solution_low"):
            alerts.append(self.build_alert("cleaning_solution_low", "warning", "Solution nettoyante basse"))

        lifespan = status.get("lifespan") or {}
        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "brush", "Brosse principale", int(lifespan.get("brush", 100)), True
            ),
            self.build_consumable(
                "side_brush",
                "Brosses latérales",
                int(lifespan.get("sideBrush", 100)),
                True,
            ),
            self.build_consumable(
                "filter", "Filtre HEPA", int(lifespan.get("heap", 100)), True
            ),
            self.build_consumable(
                "mop_pad", "Patins serpillière", int(lifespan.get("mop", 100)), True
            ),
        ]
        for l_key, c_key, c_label in (
            ("unitCare", "unit_care", "Entretien unité"),
            ("cleaningSolution", "cleaning_solution", "Solution nettoyante"),
            ("deodorizer", "deodorizer", "Désodorisant"),
            ("dustBag", "dust_bag", "Sac station OMNI"),
        ):
            if l_key in lifespan:
                consumables.append(self.build_consumable(c_key, c_label, int(lifespan[l_key]), True))

        bat = status.get("battery")
        suction = status.get("suction_speed")
        aq = status.get("air_quality")
        child_lock_raw = status.get("child_lock")

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=model_str,
            name=str(raw.get("nick") or raw.get("name") or f"Deebot {native_id}"),
            category=category,
            room=raw.get("room"),
            connection_mode="cloud_mqtt",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=str(status.get("mop_mode") or "sweep_and_mop"),
            elapsed_seconds=int(status["time"]) if status.get("time") is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(child_lock_raw) if child_lock_raw is not None else None,
            supported_programs=["auto", "spot", "custom_area", "edge", "yiko_ai"],
            supported_options={
                "suction": ["quiet", "standard", "max", "max_plus"],
                "suction_speed": ["quiet", "standard", "max", "max_plus"],
                "mop_mode": ["sweep", "mop", "sweep_and_mop", "mop_after_sweep"],
                "water_level": ["low", "medium", "high", "ultrahigh"],
                "tru_edge": ["on", "off"],
                "hot_water_wash": ["on", "off"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery": bat,
                "battery_pct": bat,
                "cleaned_area_m2": status.get("area"),
                "suction": suction,
                "suction_speed": suction,
                "water_level": status.get("water_level"),
                "tru_edge": status.get("tru_edge"),
                "hot_water_wash": status.get("hot_water_wash"),
                "air_quality": aq,
                "rooms": raw.get("rooms", []),
                "aivi": aivi,
                "supports_auto_empty": True,
                "supports_mop_wash": True,
                "supports_mop_dry": True,
                "dock": {
                    "CLEANWATER_TANK": clean_tank,
                    "DIRTYWATER_TANK": dirty_tank,
                    "DUSTBAG": dustbag,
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
        if command == CMD_START and (params.get("rooms") or params.get("segments")):
            cmd_key = "spot_area"
        else:
            cmd_map = {
                CMD_START: "clean",
                CMD_PAUSE: "pause",
                CMD_STOP: "stop",
                CMD_DOCK_RETURN: "charge",
                CMD_DOCK_EMPTY: "empty_dust",
                CMD_DOCK_WASH_MOP: "wash_mop",
                CMD_DOCK_DRY_MOP: "dry_mop",
                CMD_SET_PROGRAM: "spot_area",
                CMD_SET_OPTION: "set_option",
                CMD_SET_CHILD_LOCK: "set_child_lock",
                CMD_RESET_CONSUMABLE: "reset_lifespan",
            }
            if command not in cmd_map:
                raise AdapterConnectionError(f"Unsupported ECOVACS command: {command}")
            cmd_key = cmd_map[command]

        await self._request(
            "POST",
            f"/devices/{appliance_id}/command",
            {"cmd": cmd_key, "params": params, "mqHost": self._mq_host},
        )
