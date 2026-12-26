"""Miele@home / Miele Domestic IoT adapter."""
from __future__ import annotations

import asyncio
import base64
import logging
import re
import secrets
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)
from urllib.parse import parse_qs, urlparse

import aiohttp

from ..const import (
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_SET_DELAY_START,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

MIELE_API_BASE = "https://rest-eu.domestic.miele-iot.com/v1"
MIELE_THIRD_PARTY_API_BASE = "https://api.mcs3.miele.com/v1"
MIELE_OAUTH_AUTH_URL = "https://api.mcs3.miele.com/oauth/auth"
MIELE_OAUTH_URL = "https://api.mcs3.miele.com/oauth/token"
MIELE_THIRD_PARTY_TOKEN_URL = "https://api.mcs3.miele.com/thirdparty/token"
MIELE_REDIRECT_URI = "https://www.miele.com"
MIELE_GIGYA_URL = "https://accounts.eu1.gigya.com/accounts.login"

_STATUS_MAP: dict[int, str] = {
    1: "idle",       # Off
    2: "idle",       # Stand-by
    3: "idle",       # Programmed
    4: "delayed",    # Waiting to start
    5: "running",    # In use
    6: "paused",     # Pause
    7: "finished",   # End
    8: "error",      # Failure
    9: "paused",     # Program interrupted
    10: "idle",      # Idle
    11: "paused",    # Rinse hold
    12: "error",     # Service
    13: "running",   # Superfreezing
    14: "running",   # Supercooling
    15: "running",   # Superheating
    144: "idle",     # Default
    145: "idle",     # Locked
    146: "idle",     # Demo
}

_TYPE_MAP: dict[int, ApplianceCategory] = {
    1: ApplianceCategory.LAUNDRY,       # Washing machine
    2: ApplianceCategory.LAUNDRY,       # Tumble dryer
    7: ApplianceCategory.DISHWASHER,    # Dishwasher
    12: ApplianceCategory.COOKING,      # Oven
    13: ApplianceCategory.COOKING,      # Oven microwave
    14: ApplianceCategory.COOKING,      # Hob
    15: ApplianceCategory.COOKING,      # Steam oven
    16: ApplianceCategory.COOKING,      # Microwave
    17: ApplianceCategory.COFFEE,       # Coffee system
    18: ApplianceCategory.COOKING,      # Hood
    19: ApplianceCategory.REFRIGERATION, # Fridge
    20: ApplianceCategory.REFRIGERATION, # Freezer
    21: ApplianceCategory.REFRIGERATION, # Fridge/freezer
    23: ApplianceCategory.ROBOT_VACUUM,  # Robot vacuum (Scout)
    24: ApplianceCategory.LAUNDRY,       # Washer-dryer
    27: ApplianceCategory.COOKING,       # Dialog oven
    32: ApplianceCategory.REFRIGERATION, # Wine unit
    33: ApplianceCategory.REFRIGERATION, # Wine conditioning unit
    34: ApplianceCategory.REFRIGERATION, # Wine storage unit
    45: ApplianceCategory.COOKING,       # Hob with integrated extractor
    68: ApplianceCategory.COOKING,       # Steam oven with microwave
}


class MieleAdapter(BaseApplianceAdapter):
    """Adapter for Miele@home cloud (Gigya/OAuth2 + rest-eu.domestic.miele-iot.com) and local."""

    brand_key = "miele"
    display_name = "Miele"
    supports_local = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._program_maps: dict[str, dict[str, int | str]] = {}
        self._programs_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"http://{host}"
            return f"{host}/v1"
        if (
            self.config.get(CONF_CLIENT_ID)
            or self.config.get(CONF_CLIENT_SECRET)
            or self.config.get(CONF_TOKEN)
        ):
            return MIELE_THIRD_PARTY_API_BASE
        return MIELE_API_BASE

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.get(CONF_TOKEN, '')}",
            "Accept": "application/json",
            "Content-Type": "application/json",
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
                    err_txt = (await resp.text())[:200]
                    raise AdapterAuthError(
                        f"Miele authentication failed (HTTP {resp.status}){f': {err_txt}' if err_txt else ''}"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    if resp.status == 400 and (
                        "token" in url
                        or "invalid_client" in text
                        or "invalid_grant" in text
                        or "unauthorized" in text.lower()
                    ):
                        raise AdapterAuthError(f"Miele authentication failed: {text[:200]}")
                    raise AdapterConnectionError(
                        f"Miele API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"devices": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Miele connection error: {err}") from err

    @staticmethod
    def _basic_auth_header(client_id: str, client_secret: str) -> str:
        raw = f"{client_id}:{client_secret}".encode("utf-8")
        return f"Basic {base64.b64encode(raw).decode('ascii')}"

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        client_id = self.config.get(CONF_CLIENT_ID)
        client_secret = self.config.get(CONF_CLIENT_SECRET)
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)

        if refresh_token:
            form: dict[str, Any] = {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            req_headers: dict[str, str] = {
                "Content-Type": "application/x-www-form-urlencoded"
            }
            if client_id:
                form["client_id"] = client_id
            if client_secret:
                form["client_secret"] = client_secret
            if client_id and client_secret:
                req_headers["Authorization"] = self._basic_auth_header(
                    str(client_id), str(client_secret)
                )
            region_r = str(self.config.get(CONF_REGION) or "fr-FR")
            vg_r = "fr-FR" if region_r.lower() == "eu" else region_r
            token_url = (
                f"{MIELE_THIRD_PARTY_TOKEN_URL}?vg={vg_r}"
                if (client_id and client_secret)
                else MIELE_OAUTH_URL
            )
            try:
                payload = await self._request(
                    "POST",
                    token_url,
                    data=form,
                    headers=req_headers,
                )
                access_token = payload.get("access_token")
                if not access_token:
                    raise AdapterAuthError("Miele OAuth2 refresh returned no access_token")
                self.config[CONF_TOKEN] = access_token
                if payload.get("refresh_token"):
                    self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
                return {
                    CONF_TOKEN: self.config[CONF_TOKEN],
                    CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
                }
            except AdapterAuthError as refresh_err:
                # If refresh_token expired or was rejected, fall back to full OAuth2 re-login
                # when credentials are available instead of failing permanently.
                if not (username and password):
                    raise
                _LOGGER.info(
                    "Miele refresh_token rejected (%s), falling back to full OAuth2 login",
                    refresh_err,
                )
                self.config[CONF_TOKEN] = ""
                self.config[CONF_REFRESH_TOKEN] = ""

        if client_id and client_secret and username and password:
            region = str(self.config.get(CONF_REGION) or "fr-FR")
            vg = "fr-FR" if region.lower() == "eu" else region
            oauth_state = secrets.token_hex(8)
            login_referer = (
                f"https://api.mcs3.miele.com/thirdparty/login?client_id={client_id}"
                f"&response_type=code&redirect_uri={MIELE_REDIRECT_URI}&state={oauth_state}"
            )
            try:
                async with self.session.request(
                    "POST",
                    MIELE_OAUTH_AUTH_URL,
                    data={
                        "email": username,
                        "password": password,
                        "response_type": "code",
                        "redirect_uri": MIELE_REDIRECT_URI,
                        "state": oauth_state,
                        "client_id": client_id,
                        "vgInformationSelector": vg,
                    },
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Origin": "https://api.mcs3.miele.com",
                        "Referer": login_referer,
                    },
                    allow_redirects=False,
                ) as auth_resp:
                    if auth_resp.status in (401, 403):
                        raise AdapterAuthError("Miele 3rd Party credentials rejected")
                    location = auth_resp.headers.get("Location", "")
                    code = parse_qs(urlparse(location).query).get("code", [None])[0]
                    if not code and auth_resp.status == 200:
                        body = await auth_resp.text()
                        # Check for authorization code embedded in JS redirect, meta refresh, or hidden <form method="get">
                        m_code = re.search(r"[?&]code=([A-Za-z0-9._~-]+)", body)
                        if m_code:
                            code = m_code.group(1)
                        if not code and "<form" in body.lower():
                            # Extract all <input> name/value pairs regardless of attribute order
                            consent_data: dict[str, str] = {}
                            for tag_m in re.finditer(r"<input\b[^>]*>", body, re.IGNORECASE):
                                tag = tag_m.group(0)
                                nm = re.search(r'\bname=["\']([^"\']+)["\']', tag, re.IGNORECASE)
                                vm = re.search(r'\bvalue=["\']([^"\']*)["\']', tag, re.IGNORECASE)
                                if nm and vm:
                                    consent_data[nm.group(1)] = vm.group(1)
                            if consent_data.get("code"):
                                code = consent_data["code"]
                            elif consent_data:
                                # Submit OAuth2 consent/grant form if Miele returned a confirmation step
                                action_m = re.search(r'<form[^>]*action=["\']([^"\']+)["\']', body, re.IGNORECASE)
                                action_path = action_m.group(1) if action_m else "/oauth/auth"
                                action_url = (
                                    action_path
                                    if action_path.startswith("http")
                                    else f"https://api.mcs3.miele.com{action_path}"
                                )
                                async with self.session.request(
                                    "POST",
                                    action_url,
                                    data=consent_data,
                                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                                    allow_redirects=False,
                                ) as consent_resp:
                                    c_loc = consent_resp.headers.get("Location", "")
                                    code = parse_qs(urlparse(c_loc).query).get("code", [None])[0]
                        if not code:
                            title_m = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
                            forms = re.findall(r"<form[^>]*>", body, re.IGNORECASE)
                            _LOGGER.warning(
                                "Miele OAuth2 HTTP 200 without code (title=%r, forms=%r, snippet=%r)",
                                title_m.group(1).strip() if title_m else "",
                                forms,
                                re.sub(r"\s+", " ", body)[:300],
                            )
                    if not code:
                        raise AdapterAuthError(
                            f"Miele OAuth2 auth did not return an authorization code (HTTP {auth_resp.status})"
                        )
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
                raise AdapterConnectionError(f"Miele OAuth2 auth error: {err}") from err

            token_form = {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": MIELE_REDIRECT_URI,
                "client_id": client_id,
                "client_secret": client_secret,
                "vg": vg,
            }
            token_url_auth = f"{MIELE_THIRD_PARTY_TOKEN_URL}?vg={vg}"
            payload = await self._request(
                "POST",
                token_url_auth,
                data=token_form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            access_token = payload.get("access_token")
            if not access_token:
                raise AdapterAuthError("Miele 3rd Party login returned no access_token")
            self.config[CONF_TOKEN] = access_token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            return {
                CONF_TOKEN: self.config[CONF_TOKEN],
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
            }

        if username and password and not self.config.get(CONF_TOKEN):
            gigya_resp = await self._request(
                "POST",
                MIELE_GIGYA_URL,
                data={
                    "loginID": username,
                    "password": password,
                    "apiKey": self.config.get("gigya_api_key", ""),
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if gigya_resp.get("errorCode", 0) != 0:
                raise AdapterAuthError(
                    f"Miele Gigya login failed: {gigya_resp.get('errorMessage', 'unknown')}"
                )
            session_token = (
                gigya_resp.get("sessionInfo", {}).get("sessionToken")
                or gigya_resp.get("access_token")
            )
            if not session_token:
                raise AdapterAuthError("Miele Gigya login returned no session token")
            self.config[CONF_TOKEN] = session_token
            return {CONF_TOKEN: session_token}

        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing Miele credentials or OAuth token")
        return None

    async def _fetch_device_extras(
        self, did: str
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Fetch /programs (15-min cache) and /actions in parallel for one appliance."""
        now = time.monotonic()
        cached_progs = self._programs_cache.get(did)

        async def _get_programs() -> list[dict[str, Any]]:
            if cached_progs is not None and (now - cached_progs[0]) < 900.0:
                return cached_progs[1]
            try:
                progs = await self._request("GET", f"/devices/{did}/programs?language=fr")
                parsed: list[dict[str, Any]] = []
                if isinstance(progs, list):
                    parsed = progs
                elif isinstance(progs, dict) and isinstance(progs.get("devices"), list):
                    parsed = progs["devices"]
                self._programs_cache[did] = (now, parsed)
                return parsed
            except Exception:
                return cached_progs[1] if cached_progs is not None else []

        async def _get_actions() -> dict[str, Any]:
            try:
                acts = await self._request("GET", f"/devices/{did}/actions")
                return acts if isinstance(acts, dict) else {}
            except Exception:
                return {}

        programs_raw, actions_raw = await asyncio.gather(_get_programs(), _get_actions())
        return programs_raw, actions_raw

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._request("GET", "/devices?language=fr")
        entries = [
            (str(device_id), raw)
            for device_id, raw in payload.items()
            if isinstance(raw, dict)
        ]
        if not entries:
            return []
        extras_list = await asyncio.gather(
            *(self._fetch_device_extras(did) for did, _ in entries)
        )
        return [
            self.normalize_appliance(
                did,
                raw,
                programs_raw=programs_raw,
                actions_raw=actions_raw,
            )
            for (did, raw), (programs_raw, actions_raw) in zip(entries, extras_list)
        ]

    def normalize_appliance(
        self,
        device_id: str,
        raw: dict[str, Any],
        *,
        programs_raw: list[dict[str, Any]] | None = None,
        actions_raw: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        ident = raw.get("ident", {})
        type_info = ident.get("type", {})
        type_raw = type_info.get("value_raw")
        type_loc = str(type_info.get("value_localized") or "")
        category = (
            _TYPE_MAP.get(int(type_raw))
            if isinstance(type_raw, int)
            else None
        ) or self.infer_category(type_loc)

        state_block = raw.get("state", {})
        status_block = state_block.get("status", {})
        status_raw = status_block.get("value_raw")
        state = (
            _STATUS_MAP.get(int(status_raw), "idle")
            if isinstance(status_raw, int)
            else self.normalize_state(status_block.get("value_localized"))
        )
        if state_block.get("signalFailure") is True:
            state = "error"

        program_id = state_block.get("programID", {})
        program_name = program_id.get("value_localized") or program_id.get("key_localized")
        phase_block = state_block.get("programPhase", {})
        program_phase = phase_block.get("value_localized")
        anti_crease = (
            phase_block.get("value_raw") == 260
            or "anticrease" in str(program_phase or "").lower().replace("-", "").replace(" ", "")
        )

        remaining_s = self._hm_to_seconds(state_block.get("remainingTime"))
        elapsed_s = self._hm_to_seconds(state_block.get("elapsedTime"))
        delay_s = self._hm_to_seconds(state_block.get("startTime"))

        target_temp = self._decode_miele_temp(state_block.get("targetTemperature"))
        current_temp = self._decode_miele_temp(state_block.get("temperature"))

        # Multi-zone temperatures (fridge, freezer, wine cooler)
        temp_zones: list[dict[str, Any]] = []
        raw_cur_temps = state_block.get("temperature") or []
        raw_tgt_temps = state_block.get("targetTemperature") or []
        max_zones = max(
            len(raw_cur_temps) if isinstance(raw_cur_temps, list) else 0,
            len(raw_tgt_temps) if isinstance(raw_tgt_temps, list) else 0,
        )
        for z_idx in range(max_zones):
            c_val = self._decode_miele_temp(raw_cur_temps[z_idx:z_idx + 1]) if isinstance(raw_cur_temps, list) else None
            t_val = self._decode_miele_temp(raw_tgt_temps[z_idx:z_idx + 1]) if isinstance(raw_tgt_temps, list) else None
            if c_val is not None or t_val is not None:
                temp_zones.append({"zone": z_idx, "current": c_val, "target": t_val})

        core_temp = self._decode_miele_temp(state_block.get("coreTemperature"))
        core_target_temp = self._decode_miele_temp(state_block.get("coreTargetTemperature"))
        vent_step = state_block.get("ventilationStep", {}).get("value_raw") if isinstance(state_block.get("ventilationStep"), dict) else None
        ambient_light = state_block.get("ambientLight")
        plate_steps = state_block.get("plateStep")
        battery_pct = state_block.get("batteryLevel")
        modes_val = state_block.get("modes")

        # Programs & actions discovery
        supported_programs: list[str] = []
        program_map: dict[str, int | str] = {}
        for p in programs_raw or []:
            if not isinstance(p, dict):
                continue
            pid = p.get("programId")
            pname = str(p.get("program") or p.get("name") or pid or "").strip()
            if pname:
                supported_programs.append(pname)
                if pid is not None:
                    program_map[pname] = pid
                    program_map[str(pid)] = pid
        if program_map:
            self._program_maps[device_id] = program_map

        supported_options: dict[str, list[str]] = {}
        if isinstance(actions_raw, dict):
            if isinstance(actions_raw.get("modes"), list) and actions_raw["modes"]:
                supported_options["modes"] = [str(m) for m in actions_raw["modes"]]
            if isinstance(actions_raw.get("ventilationStep"), list) and actions_raw["ventilationStep"]:
                supported_options["ventilationStep"] = [str(v) for v in actions_raw["ventilationStep"]]
            if actions_raw.get("light"):
                supported_options["light"] = ["on", "off"]
            if actions_raw.get("ambientLight"):
                supported_options["ambientLight"] = ["on", "off"]

        spin_raw = state_block.get("spinningSpeed", {}).get("value_raw")
        spin_speed = f"{spin_raw} rpm" if isinstance(spin_raw, int) and spin_raw > 0 else None
        dryness = state_block.get("dryingStep", {}).get("value_localized")

        remote = state_block.get("remoteEnable", {})
        remote_start_ready: bool | None = None
        if remote:
            remote_start_ready = bool(
                remote.get("fullRemoteControl") or remote.get("mobileStart")
            )

        eco = state_block.get("ecoFeedback") or {}
        energy_kwh = None
        if isinstance(eco, dict):
            cur_energy = eco.get("currentEnergyConsumption") or eco.get(
                "ECO_FEEDBACK_ENERGY_CONSUMPTION"
            )
            if isinstance(cur_energy, dict):
                energy_kwh = cur_energy.get("value")
            elif isinstance(cur_energy, (int, float)):
                energy_kwh = float(cur_energy)

        water_l = None
        if isinstance(eco, dict):
            cur_water = eco.get("currentWaterConsumption")
            if isinstance(cur_water, dict):
                water_l = cur_water.get("value")

        consumables: list[ConsumableItem] = []
        # TwinDos consumables
        twindos = raw.get("twinDos") or state_block.get("twinDos") or {}
        for idx, key in enumerate(("phase1", "phase2"), start=1):
            val = twindos.get(key)
            if val is None:
                val = state_block.get(f"twinDosPhase{idx}")
            if val is not None:
                consumables.append(
                    self.build_consumable(f"twindos_{idx}", f"TwinDos Phase {idx}", int(val))
                )

        # Air filter saturation
        air_sat = (
            state_block.get("AIR_FILTER_SATURATION")
            if state_block.get("AIR_FILTER_SATURATION") is not None
            else raw.get("airFilterSaturation")
        )
        if air_sat is not None:
            remaining_filter = max(0, 100 - int(air_sat))
            consumables.append(
                self.build_consumable("air_filter", "Filtre à air", remaining_filter, resettable=True)
            )

        alerts: list[ApplianceAlert] = []
        status_loc = str(status_block.get("value_localized") or "").strip()
        phase_loc = str(program_phase or "").strip()
        low_consumables = [c.label for c in consumables if c.remaining_pct <= 25]
        info_reasons: list[str] = []
        if state_block.get("signalDoor") is True:
            info_reasons.append("Porte ouverte")
        if low_consumables:
            info_reasons.append(f"Niveau bas : {', '.join(low_consumables)}")
        if state_block.get("dryingStep", {}).get("value_localized"):
            pass
        for raw_msg_key in ("infoText", "failureText", "message", "hint"):
            msg_val = state_block.get(raw_msg_key)
            if isinstance(msg_val, dict):
                msg_val = msg_val.get("value_localized") or msg_val.get("value_raw")
            if msg_val:
                info_reasons.append(str(msg_val))
        if not info_reasons:
            if phase_loc:
                info_reasons.append(f"Phase : {phase_loc}")
            elif status_loc:
                info_reasons.append(f"Statut : {status_loc}")
            info_reasons.append(
                "Vérifiez l'écran de l'appareil (ex. filtre, bac, TwinDos, sel ou fin de cycle)"
            )
        detail_suffix = " — ".join(info_reasons)
        if state_block.get("signalFailure"):
            alerts.append(
                self.build_alert("miele_failure", "critical", f"Défaut Miele : {detail_suffix}")
            )
        if state_block.get("signalInfo"):
            alerts.append(
                self.build_alert("miele_info", "info", f"Information Miele : {detail_suffix}")
            )

        light_val = state_block.get("light")
        is_on = status_raw not in (1, 2) if isinstance(status_raw, int) else None

        return ApplianceDevice(
            uid=self.make_uid(device_id),
            entry_id=self.entry_id,
            native_id=device_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(ident.get("deviceIdentLabel", {}).get("techType") or type_loc),
            name=str(ident.get("deviceName") or type_loc or device_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=status_raw != 255,
            state=state,
            program_name=program_name,
            program_phase=program_phase,
            remaining_seconds=remaining_s,
            elapsed_seconds=elapsed_s,
            delay_start_seconds=delay_s,
            target_temp=target_temp,
            current_temp=current_temp,
            spin_speed=spin_speed,
            dryness_level=dryness,
            supports_power=True,
            is_on=is_on,
            supports_start_pause=not (
                isinstance(actions_raw, dict)
                and not is_on
                and not actions_raw.get("processAction")
            ),
            supports_stop=not (
                isinstance(actions_raw, dict)
                and not is_on
                and not actions_raw.get("processAction")
            ),
            supports_delay_start=not (
                isinstance(actions_raw, dict)
                and not is_on
                and not actions_raw.get("startTime")
            ),
            remote_start_ready=remote_start_ready,
            door_open=state_block.get("signalDoor"),
            supported_programs=supported_programs,
            supported_options=supported_options,
            energy_kwh_cycle=float(energy_kwh) if energy_kwh is not None else None,
            water_l_cycle=float(water_l) if water_l is not None else None,
            consumables=consumables,
            alerts=alerts,
            extra={
                "anti_crease": anti_crease,
                "light": light_val,
                "ambient_light": ambient_light,
                "ventilation_step": vent_step,
                "temperature_zones": temp_zones,
                "zones": [
                    {
                        "name": f"Zone {z['zone'] + 1}",
                        "current_temp": z["current"],
                        "target_temp": z["target"],
                    }
                    for z in temp_zones
                ],
                "core_temp": core_temp,
                "core_target_temp": core_target_temp,
                "plate_steps": plate_steps,
                "battery": battery_pct,
                "battery_pct": battery_pct,
                "modes": modes_val,
                "eco_feedback": eco,
                "program_map": program_map,
                "available_actions": actions_raw or {},
            },
        )

    @staticmethod
    def _hm_to_seconds(hm: Any) -> int | None:
        if not isinstance(hm, list) or len(hm) < 2:
            return None
        try:
            hours, minutes = int(hm[0]), int(hm[1])
            if hours < 0 or minutes < 0:
                return None
            return hours * 3600 + minutes * 60
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _decode_miele_temp(temp_list: Any) -> float | None:
        if not isinstance(temp_list, list) or not temp_list:
            return None
        first = temp_list[0]
        if not isinstance(first, dict):
            return None
        raw_val = first.get("value_raw")
        if raw_val is None or raw_val == -32768:
            return None
        return round(float(raw_val) / 100.0, 1)

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        cmd_upper = command.upper()
        if command == CMD_START or cmd_upper == "START":
            body: dict[str, Any] = {"processAction": 1}
        elif command == CMD_PAUSE or cmd_upper == "PAUSE":
            body = {"processAction": 2}
        elif command == CMD_STOP or cmd_upper == "STOP":
            body = {"processAction": 3}
        elif command == CMD_POWER_ON:
            body = {"powerOn": True}
        elif command == CMD_POWER_OFF:
            body = {"powerOff": True}
        elif cmd_upper in ("LIGHT_ON", "LIGHT_OFF"):
            body = {"light": 1 if cmd_upper == "LIGHT_ON" else 2}
        elif cmd_upper in ("AMBIENT_LIGHT_ON", "AMBIENT_LIGHT_OFF"):
            body = {"ambientLight": 1 if cmd_upper == "AMBIENT_LIGHT_ON" else 2}
        elif cmd_upper in ("SET_VENTILATION", "SET_FAN_SPEED"):
            body = {"ventilationStep": int(params.get("speed", params.get("step", 1)))}
        elif command == CMD_SET_TEMPERATURE or cmd_upper in ("SET_TEMP", "SET_TARGET_TEMP"):
            zone = int(params.get("zone", 0))
            temp_val = float(params.get("temperature", params.get("temp", 0)))
            body = {"targetTemperature": [{"zone": zone, "value": temp_val}]}
        elif command == CMD_SET_DELAY_START:
            if "seconds" in params:
                delay_min = max(0, int(params["seconds"]) // 60)
            else:
                delay_min = max(0, int(params.get("minutes", params.get("delay_minutes", 0))))
            body = {"startTime": [delay_min // 60, delay_min % 60]}
        elif cmd_upper in ("SUPERCOOL_ON", "SUPERCOOL_OFF"):
            body = {"modes": 2 if cmd_upper == "SUPERCOOL_ON" else 1}
        elif cmd_upper in ("SUPERFREEZE_ON", "SUPERFREEZE_OFF"):
            body = {"modes": 2 if cmd_upper == "SUPERFREEZE_ON" else 1}
        elif command == CMD_SET_OPTION or cmd_upper == "SET_MODE":
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                if opt in ("mode", "modes"):
                    body = {"modes": int(val)}
                elif opt == "holiday":
                    body = {"modes": 2 if str(val).lower() in ("true", "1", "on") or val is True else 1}
                elif opt == "ventilationStep":
                    body = {"ventilationStep": int(val)}
                elif opt in ("light", "ambientLight"):
                    is_on_opt = str(val).lower() in ("on", "true", "1") or val is True
                    body = {opt: 1 if is_on_opt else 2}
                else:
                    body = {opt: val}
            elif "mode" in params or "modes" in params:
                body = {"modes": int(params.get("modes", params.get("mode", 1)))}
            elif "ventilationStep" in params:
                body = {"ventilationStep": int(params["ventilationStep"])}
            elif "light" in params:
                body = {"light": 1 if params["light"] else 2}
            elif "ambientLight" in params:
                body = {"ambientLight": 1 if params["ambientLight"] else 2}
            else:
                body = dict(params)
        elif cmd_upper == "SET_DEVICE_NAME":
            body = {"deviceName": str(params.get("name", ""))}
        elif cmd_upper == "REMOTE_START_ACTIVATE":
            body = {"processAction": 1}
        elif command == CMD_SET_PROGRAM:
            raw_prog = params.get("program")
            prog_map = self._program_maps.get(appliance_id, {})
            resolved_pid = prog_map.get(str(raw_prog), raw_prog)
            prog_body: dict[str, Any] = {"programId": resolved_pid}
            if isinstance(params.get("options"), dict):
                prog_body.update(params["options"])
            await self._request(
                "PUT",
                f"/devices/{appliance_id}/programs",
                json_body=prog_body,
            )
            return
        else:
            raise ValueError(f"Unsupported Miele command: {command}")

        await self._request("PUT", f"/devices/{appliance_id}/actions", json_body=body)
