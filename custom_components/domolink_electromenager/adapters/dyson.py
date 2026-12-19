"""Dyson adapter: Local MQTT (host + local_key/serial) + Cloud appapi.cp.dyson.com."""
from __future__ import annotations

import asyncio
import json
import struct
from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_RETURN,
    CMD_DOCK_WASH_MOP,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_OTP_CODE,
    CONF_PORT,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

DYSON_CLOUD_URL = "https://appapi.cp.dyson.com/v3"


def _encode_mqtt_remaining_length(length: int) -> bytes:
    encoded = bytearray()
    while True:
        digit = length % 128
        length //= 128
        if length > 0:
            digit |= 0x80
        encoded.append(digit)
        if length == 0:
            break
    return bytes(encoded)


def _encode_mqtt_utf8(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def build_mqtt_publish_packet(topic: str, payload: dict[str, Any]) -> bytes:
    """Build a minimal QoS-0 MQTT PUBLISH packet."""
    body = _encode_mqtt_utf8(topic) + json.dumps(payload).encode("utf-8")
    return b"\x30" + _encode_mqtt_remaining_length(len(body)) + body


class DysonAdapter(BaseApplianceAdapter):
    """Adapter for Dyson Air Purifiers, Dyson 360 robots, and WashG1."""

    brand_key = "dyson"
    display_name = "Dyson"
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
        self._port: int = int(config.get(CONF_PORT) or 1883)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._serial: str | None = config.get(CONF_DEVICE_ID)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._serial)
        )

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._serial)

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
        url = f"{DYSON_CLOUD_URL}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Dyson cloud authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Dyson cloud error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Dyson cloud connection error: {err}") from err

    async def _local_mqtt_publish(self, topic: str, payload: dict[str, Any]) -> None:
        if not self._host:
            raise AdapterConnectionError("Dyson local host not configured")
        try:
            reader, writer = await asyncio.open_connection(self._host, self._port)
            client_id = f"domolink_{self.entry_id}"
            var_header = _encode_mqtt_utf8("MQTT") + b"\x04\x02\x00\x3c"
            connect_payload = _encode_mqtt_utf8(client_id)
            if self._serial and self._local_key:
                var_header = _encode_mqtt_utf8("MQTT") + b"\x04\xc2\x00\x3c"
                connect_payload += _encode_mqtt_utf8(self._serial) + _encode_mqtt_utf8(
                    self._local_key
                )
            connect_body = var_header + connect_payload
            connect_pkt = (
                b"\x10" + _encode_mqtt_remaining_length(len(connect_body)) + connect_body
            )
            writer.write(connect_pkt)
            await writer.drain()
            await asyncio.wait_for(reader.read(4), timeout=5.0)

            writer.write(build_mqtt_publish_packet(topic, payload))
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except (OSError, TimeoutError) as err:
            raise AdapterConnectionError(f"Dyson local MQTT error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._is_local:
            return None
        if self._token:
            return None

        username = self.config.get(CONF_USERNAME)
        otp_code = self.config.get(CONF_OTP_CODE)
        if not username or not otp_code:
            raise AdapterAuthError(
                "Dyson requires local host+serial or cloud token/OTP"
            )

        try:
            async with self.session.post(
                f"{DYSON_CLOUD_URL}/userstatus/authenticate",
                json={"email": username, "otpCode": otp_code},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Dyson OTP code or email")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"Dyson auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Dyson auth error: {err}") from err

        token = data.get("token") or data.get("access_token")
        if not token:
            raise AdapterAuthError("Dyson auth response missing token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        if self._is_local and self.config.get("local_state"):
            return [
                self._normalize_device(
                    self._serial or "dyson_local",
                    self.config["local_state"],
                    local=True,
                )
            ]

        payload = await self._cloud_request("GET", "/manifest")
        raw_devices = (
            payload if isinstance(payload, list) else payload.get("devices", [])
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices:
            native_id = str(raw.get("serial") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(
                self._normalize_device(native_id, raw, local=self._is_local)
            )
        return devices

    def _normalize_device(
        self, native_id: str, raw: dict[str, Any], local: bool = False
    ) -> ApplianceDevice:
        product_type = str(
            raw.get("productType") or raw.get("type") or raw.get("model") or ""
        ).lower()
        name = str(raw.get("name") or f"Dyson {native_id}")
        status = raw.get("status") or raw.get("product-state") or raw

        if any(k in product_type or k in name.lower() for k in ("360", "robot", "heurist", "vis nav")):
            return self._normalize_robot(native_id, raw, status, local)
        if "washg1" in product_type or "washg1" in name.lower():
            return self._normalize_washg1(native_id, raw, status, local)
        return self._normalize_air_treatment(native_id, raw, status, local)

    def _normalize_air_treatment(
        self,
        native_id: str,
        raw: dict[str, Any],
        status: dict[str, Any],
        local: bool,
    ) -> ApplianceDevice:
        env = raw.get("environmental-data") or raw.get("airQuality") or status
        tact_raw = env.get("tact")
        current_temp = env.get("temp_c")
        if current_temp is None and tact_raw is not None and str(tact_raw).isdigit():
            current_temp = round(int(tact_raw) / 10.0 - 273.15, 1)
        hact_raw = env.get("hact")
        humidity = env.get("humidity")
        if humidity is None and hact_raw is not None and str(hact_raw).isdigit():
            humidity = int(hact_raw)

        air_quality = {
            "aqi": env.get("aqi", env.get("p25r")),
            "pm25": env.get("pm25", env.get("p25r")),
            "pm10": env.get("pm10", env.get("p10r")),
            "voc": env.get("voc", env.get("va10")),
            "no2": env.get("no2", env.get("noxl")),
            "hcho": env.get("hcho", env.get("hchr")),
            "co2": env.get("co2", env.get("co2r")),
            "humidity": humidity,
        }

        consumables: list[ConsumableItem] = []
        if "hepa_filter_pct" in status or "hflr" in status:
            pct = int(status.get("hepa_filter_pct", status.get("hflr", 100)))
            consumables.append(
                self.build_consumable("hepa_filter", "Filtre HEPA", pct, True)
            )
        if "carbon_filter_pct" in status or "cflr" in status:
            pct = int(status.get("carbon_filter_pct", status.get("cflr", 100)))
            consumables.append(
                self.build_consumable("carbon_filter", "Filtre charbon actif", pct, True)
            )
        if "cdrr" in status and str(status["cdrr"]).isdigit():
            consumables.append(
                self.build_consumable("deep_clean", "Détartrage humidificateur", int(status["cdrr"]), True)
            )

        alerts: list[ApplianceAlert] = []
        if status.get("wtke") in ("ON", True) or status.get("wath") in ("ON", True):
            alerts.append(self.build_alert("water_tank_empty", "warning", "Réservoir d'eau vide"))

        is_on = bool(
            status.get("fpwr") in ("ON", True, 1)
            or status.get("power") in ("ON", True)
        )
        oscillation = bool(status.get("oson") in ("ON", True) or status.get("oscillation"))
        night_mode = bool(status.get("nmod") in ("ON", True) or status.get("night_mode"))
        auto_mode = bool(status.get("auto") in ("ON", True) or status.get("fmod") == "AUTO" or status.get("auto_mode"))

        fnsp = status.get("fnsp")
        speed_pct = int(fnsp) * 10 if fnsp is not None and str(fnsp).isdigit() else None
        hmax_raw = status.get("hmax")
        target_temp = status.get("target_temp")
        if target_temp is None and hmax_raw is not None and str(hmax_raw).isdigit():
            target_temp = round(int(hmax_raw) / 10.0 - 273.15, 1)
        has_heat = "hmod" in status or "hmax" in status or "hp" in str(raw.get("productType") or "").lower()

        supported_options: dict[str, list[str]] = {
            "oscillation": ["on", "off"],
            "oscillation_angle": ["45", "90", "180", "350"],
            "airflow_direction": ["front", "diffused"],
            "night_mode": ["on", "off"],
            "auto_mode": ["on", "off"],
            "continuous_monitoring": ["on", "off"],
        }
        if has_heat:
            supported_options["heating_mode"] = ["on", "off"]
        if "humd" in status or "hume" in status:
            supported_options["target_humidity"] = ["30", "40", "50", "60", "70"]

        sltm = status.get("sltm")
        delay_s = int(sltm) * 60 if sltm is not None and str(sltm).isdigit() else None

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or raw.get("productType") or "Dyson Purifier"),
            name=str(raw.get("name") or f"Dyson {native_id}"),
            category=ApplianceCategory.AIR_TREATMENT,
            room=raw.get("room"),
            connection_mode="local" if local else "cloud_mqtt",
            online=bool(raw.get("online", True)),
            state="running" if is_on else "idle",
            program_name="Auto" if auto_mode else ("Night" if night_mode else "Manual"),
            delay_start_seconds=delay_s,
            current_temp=current_temp,
            target_temp=target_temp,
            min_temp=1.0 if has_heat else None,
            max_temp=37.0 if has_heat else None,
            supports_power=True,
            is_on=is_on,
            supported_programs=["auto", "night", "manual"],
            supported_options=supported_options,
            consumables=consumables,
            alerts=alerts,
            extra={
                "air_quality": air_quality,
                "pm25": air_quality["pm25"],
                "humidity": humidity,
                "speed_pct": speed_pct,
                "oscillation": oscillation,
                "night_mode": night_mode,
                "auto_mode": auto_mode,
                "heating_mode": status.get("hmod") == "HEAT",
            },
        )

    def _normalize_robot(
        self,
        native_id: str,
        raw: dict[str, Any],
        status: dict[str, Any],
        local: bool,
    ) -> ApplianceDevice:
        state = self.normalize_state(status.get("state") or raw.get("state"))
        bat = status.get("batteryChargeLevel", status.get("battery"))
        suction = str(status.get("powerMode") or "Auto")
        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or "Dyson 360"),
            name=str(raw.get("name") or "Dyson 360"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="local" if local else "cloud_mqtt",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=suction,
            supports_start_pause=True,
            supports_stop=True,
            supported_programs=["Auto", "Max", "Quick", "Quiet"],
            supported_options={"suction": ["Quiet", "Quick", "Auto", "Max"]},
            extra={
                "battery": bat,
                "battery_pct": bat,
                "suction": suction,
                "rooms": raw.get("zones", []),
            },
        )

    def _normalize_washg1(
        self,
        native_id: str,
        raw: dict[str, Any],
        status: dict[str, Any],
        local: bool,
    ) -> ApplianceDevice:
        alerts: list[ApplianceAlert] = []
        if status.get("dirty_tank_full"):
            alerts.append(
                self.build_alert("dirty_tank_full", "warning", "Réservoir d'eau sale plein")
            )
        if status.get("clean_tank_empty"):
            alerts.append(
                self.build_alert("clean_tank_empty", "warning", "Réservoir d'eau propre vide")
            )
        bat = status.get("battery")
        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or "WashG1"),
            name=str(raw.get("name") or "Dyson WashG1"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="local" if local else "cloud_mqtt",
            online=bool(raw.get("online", True)),
            state=self.normalize_state(status.get("state")),
            program_name=str(status.get("hydrationLevel") or "Level 2"),
            supported_programs=["Level 1", "Level 2", "Level 3", "Max"],
            alerts=alerts,
            consumables=[
                self.build_consumable(
                    "rollers",
                    "Rouleaux microfibres",
                    int(status.get("roller_life_pct", 100)),
                    True,
                )
            ],
            extra={
                "battery": bat,
                "battery_pct": bat,
                "hydration_level": status.get("hydrationLevel"),
                "supports_mop_wash": True,
                "supports_auto_empty": False,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            payload = {"msg": "STATE-SET", "data": {"fpwr": "ON"}}
        elif command == CMD_POWER_OFF:
            payload = {"msg": "STATE-SET", "data": {"fpwr": "OFF"}}
        elif command == CMD_RESET_CONSUMABLE:
            payload = {"msg": "STATE-SET", "data": {"rstf": "RSTF"}}
        elif command == CMD_SET_OPTION:
            data: dict[str, Any] = {}
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                on_off = "ON" if (str(val).lower() in ("on", "true", "1") or val is True) else "OFF"
                if opt == "speed_pct":
                    step = max(1, min(10, round(int(val) / 10)))
                    data["fnsp"] = f"{step:04d}"
                elif opt == "oscillation":
                    data["oson"] = on_off
                elif opt == "oscillation_angle":
                    data["ancp"] = f"{int(val):04d}"
                elif opt == "airflow_direction":
                    data["fdir"] = "ON" if str(val).lower() == "front" else "OFF"
                elif opt == "night_mode":
                    data["nmod"] = on_off
                elif opt == "auto_mode":
                    data["auto"] = on_off
                elif opt == "continuous_monitoring":
                    data["rhtm"] = on_off
                elif opt == "heating_mode":
                    data["hmod"] = "HEAT" if on_off == "ON" else "OFF"
                elif opt == "target_humidity":
                    data["humd"] = f"{int(val):04d}"
                elif opt == "suction":
                    data["powerMode"] = str(val)
                else:
                    data[opt] = val
            else:
                if "oscillation" in params:
                    data["oson"] = "ON" if params["oscillation"] else "OFF"
                if "night_mode" in params:
                    data["nmod"] = "ON" if params["night_mode"] else "OFF"
                if "auto_mode" in params:
                    data["auto"] = "ON" if params["auto_mode"] else "OFF"
            payload = {"msg": "STATE-SET", "data": data or params}
        elif command == CMD_SET_TEMPERATURE:
            payload = {
                "msg": "STATE-SET",
                "data": {"hmax": str(int((params.get("temperature", 20) + 273.15) * 10))},
            }
        elif command in (CMD_START, CMD_PAUSE, CMD_STOP, CMD_DOCK_RETURN, CMD_DOCK_WASH_MOP, CMD_SET_PROGRAM):
            payload = {"msg": "STATE-SET", "data": {"command": command, **params}}
        else:
            raise AdapterConnectionError(f"Unsupported Dyson command: {command}")

        if self._is_local:
            topic = f"{self.config.get('product_type', '438')}/{appliance_id}/command"
            await self._local_mqtt_publish(topic, payload)
            return

        await self._cloud_request(
            "POST", f"/devices/{appliance_id}/command", payload
        )
