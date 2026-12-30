"""Samsung Local (via Home Assistant LocalThings integration) adapter.

Reads devices and entities exposed locally over CoAP-DTLS by `mbillow/localthings`
(https://github.com/mbillow/localthings), with zero cloud dependency and no
24-hour SmartThings PAT expiration.
"""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import re
from typing import Any

from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterConnectionError, BaseApplianceAdapter

_LOGGER = logging.getLogger(__name__)

_PHASE_FR: dict[str, str] = {
    "none": "Veille",
    "idle": "Veille",
    "ready": "Prêt",
    "delaywash": "Départ différé",
    "delay_wash": "Départ différé",
    "weight_sensing": "Pesée",
    "weightsensing": "Pesée",
    "weighing": "Pesée",
    "prewash": "Prélavage",
    "pre_wash": "Prélavage",
    "wash": "Lavage",
    "washing": "Lavage",
    "rinse": "Rinçage",
    "rinsing": "Rinçage",
    "spin": "Essorage",
    "spinning": "Essorage",
    "drying": "Séchage",
    "dry": "Séchage",
    "cooling": "Refroidissement",
    "wrinkle_prevent": "Anti-froissage",
    "wrinkleprevent": "Anti-froissage",
    "finish": "Terminé",
    "finished": "Terminé",
    "complete": "Terminé",
    "completed": "Terminé",
    "pause": "En pause",
    "paused": "En pause",
    "run": "En cours",
    "running": "En cours",
    "stop": "Arrêté",
    "stopped": "Arrêté",
    "off": "Éteint",
    "airwash": "AirWash",
    "steam": "Vapeur",
    "sanitizing": "Hygiène",
}

# Samsung Washer Cycle Table 02 (LocalThings translation_key == "washer_cycle_table_02")
_WASHER_CYCLE_TABLE_02_FR: dict[str, str] = {
    "1b": "Coton",
    "1c": "Eco 40-60",
    "1e": "Rapide 15 minutes",
    "1f": "Froid intense",
    "20": "Vapeur hygiène",
    "21": "Couleurs",
    "22": "Laine",
    "23": "Vêtements d'extérieur",
    "24": "Draps",
    "25": "Synthétiques",
    "26": "Délicat",
    "27": "Rinçage + essorage",
    "28": "Vidange / essorage",
    "2a": "Jeans",
    "2e": "Spécial bébé",
    "2f": "Vêtements de sport",
    "30": "Temps nuageux",
    "32": "Chemises",
    "33": "Serviettes",
    "34": "Mixte",
    "3a": "Nettoyage du tambour",
}


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    s = str(val).strip()
    if not s or s.lower() in ("unknown", "unavailable", "none", "null", "nan"):
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def _parse_remaining_seconds(state_str: str, unit: str = "") -> int | None:
    s = str(state_str or "").strip()
    if not s or s.lower() in ("unknown", "unavailable", "none", "null"):
        return None
    # ISO timestamp (e.g. finish_time / completion_time = "2026-12-30T16:45:00+00:00")
    if "T" in s and "-" in s:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            delta = int((dt - datetime.now(timezone.utc)).total_seconds())
            return max(0, delta)
        except ValueError:
            pass
    # HH:MM or HH:MM:SS
    if ":" in s:
        parts = s.split(":")
        try:
            nums = [int(p) for p in parts]
            if len(nums) == 2:
                return max(0, nums[0] * 3600 + nums[1] * 60)
            if len(nums) == 3:
                return max(0, nums[0] * 3600 + nums[1] * 60 + nums[2])
        except ValueError:
            pass
    num = _safe_float(s)
    if num is None or num < 0:
        return None
    u = unit.lower()
    if u in ("s", "sec", "secs", "second", "seconds"):
        return int(num)
    if u in ("h", "hr", "hrs", "hour", "hours"):
        return int(num * 3600)
    return int(num * 60)


def _infer_category(model: str, name: str, entity_ids: list[str]) -> ApplianceCategory:
    blob = f"{model} {name} {' '.join(entity_ids)}".lower()
    if any(k in blob for k in ("dishwasher", "lave-vaisselle", "lave_vaisselle")):
        return ApplianceCategory.DISHWASHER
    if any(k in blob for k in ("washer", "dryer", "laundry", "lave-linge", "lave_linge", "seche", "sèche", "spin", "rinse", "essorage", "rincage", "rinçage")):
        return ApplianceCategory.LAUNDRY
    if any(k in blob for k in ("fridge", "refrigerator", "freezer", "frigo", "réfrigérateur")):
        return ApplianceCategory.REFRIGERATION
    if any(k in blob for k in ("oven", "cooktop", "hood", "microwave", "four", "plaque", "hotte")):
        return ApplianceCategory.COOKING
    if any(k in blob for k in ("robot", "vacuum", "jetbot", "aspirateur")):
        return ApplianceCategory.ROBOT_VACUUM
    if any(k in blob for k in ("air_conditioner", "aircon", "purifier", "clim", "ac_")):
        return ApplianceCategory.AIR_TREATMENT
    return ApplianceCategory.OTHER


def _translate_phase(raw: str | None) -> str | None:
    if not raw:
        return None
    clean = str(raw).strip()
    if not clean or clean.lower() in ("unknown", "unavailable", "none"):
        return None
    key = clean.lower().replace("-", "_").replace(" ", "_")
    return _PHASE_FR.get(key, clean.replace("_", " ").capitalize())


def _normalize_machine_state(raw_state: str | None, raw_phase: str | None, is_on: bool | None) -> str:
    st = str(raw_state or "").strip().lower()
    ph = str(raw_phase or "").strip().lower()
    if st in ("run", "running", "active", "washing", "rinsing", "spinning", "drying", "weight_sensing", "weighing"):
        return "running"
    if st in ("pause", "paused"):
        return "paused"
    if st in ("finish", "finished", "complete", "completed", "done"):
        return "finished"
    if st in ("error", "fault", "alarm"):
        return "error"
    if st in ("off", "power_off", "powered_off", "standby"):
        return "off" if is_on is False else "idle"
    if ph in ("finish", "finished", "complete", "completed"):
        return "finished"
    if ph in ("wash", "washing", "rinse", "rinsing", "spin", "spinning", "drying", "weight_sensing", "weighing", "prewash"):
        return "running"
    if ph in ("pause", "paused"):
        return "paused"
    if is_on is False:
        return "off"
    return "idle"


class LocalThingsAdapter(BaseApplianceAdapter):
    """Bridge adapter exposing Samsung appliances managed locally by `localthings`."""

    brand_key = "samsung_local"
    display_name = "Samsung Local (LocalThings)"
    supports_local = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._entity_map: dict[str, dict[str, str]] = {}
        self._program_code_map: dict[str, dict[str, str]] = {}

    def _get_localthings_devices(self) -> list[Any]:
        if self.hass is None:
            return []
        try:
            from homeassistant.helpers import device_registry as dr  # noqa: PLC0415

            dev_reg = dr.async_get(self.hass)
        except Exception:
            return []

        lt_entry_ids: set[str] = set()
        try:
            for ce in self.hass.config_entries.async_entries("localthings"):
                lt_entry_ids.add(ce.entry_id)
        except Exception:
            pass

        matched: list[Any] = []
        for dev in dev_reg.devices.values():
            has_entry = bool(lt_entry_ids and (set(dev.config_entries) & lt_entry_ids))
            has_ident = any(
                isinstance(ident, tuple) and len(ident) >= 1 and str(ident[0]).lower() == "localthings"
                for ident in (dev.identifiers or set())
            )
            if has_entry or has_ident:
                matched.append(dev)
        return matched

    async def async_authenticate(self) -> dict[str, Any] | None:
        """Verify that the LocalThings integration is installed and has at least one device."""
        if self.hass is None:
            return None
        lt_entries = []
        try:
            lt_entries = list(self.hass.config_entries.async_entries("localthings"))
        except Exception:
            pass
        devices = self._get_localthings_devices()
        if not lt_entries and not devices:
            raise AdapterConnectionError(
                "Intégration LocalThings non détectée dans Home Assistant. "
                "Installez github.com/mbillow/localthings via HACS et ajoutez votre appareil Samsung avant de configurer ce pont."
            )
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        """Read live Samsung device states from LocalThings entities in Home Assistant."""
        if self.hass is None:
            return []
        try:
            from homeassistant.helpers import (  # noqa: PLC0415
                area_registry as ar,
                entity_registry as er,
            )

            ent_reg = er.async_get(self.hass)
            area_reg = ar.async_get(self.hass)
        except Exception:
            return []

        devices = self._get_localthings_devices()
        results: list[ApplianceDevice] = []
        self._entity_map = {}
        self._program_code_map = {}

        for dev in devices:
            native_id = str(dev.id)
            dev_name = str(dev.name_by_user or dev.name or "Appareil Samsung")
            model = str(dev.model or "Samsung LocalThings")
            room: str | None = None
            if dev.area_id:
                area_entry = area_reg.async_get_area(dev.area_id)
                if area_entry is not None:
                    room = area_entry.name

            ent_entries = er.async_entries_for_device(ent_reg, dev.id, include_disabled_entities=False)
            entity_ids = [e.entity_id for e in ent_entries]
            category = _infer_category(model, dev_name, entity_ids)

            online = False
            raw_machine_state: str | None = None
            raw_phase: str | None = None
            program_name: str | None = None
            progress_pct: int | None = None
            remaining_seconds: int | None = None
            target_temp: float | None = None
            current_temp: float | None = None
            spin_speed: str | None = None
            dryness_level: str | None = None
            power_w: float | None = None
            energy_kwh_total: float | None = None
            is_on: bool | None = None
            child_lock: bool | None = None
            door_open: bool | None = None
            remote_start_ready: bool | None = None
            alerts: list[ApplianceAlert] = []
            consumables: list[ConsumableItem] = []
            supported_options: dict[str, list[str]] = {}
            extra: dict[str, Any] = {"source": "localthings"}
            controls: dict[str, str] = {}
            prog_label_to_code: dict[str, str] = {}

            for ent in ent_entries:
                eid = ent.entity_id
                st = self.hass.states.get(eid)
                if st is None:
                    continue
                val = str(st.state)
                if val.lower() not in ("unavailable", "unknown"):
                    online = True
                attrs = dict(st.attributes or {})
                domain = eid.split(".", 1)[0]
                tkey = str(getattr(ent, "translation_key", None) or "").strip().lower()
                key_hint = f"{eid} {ent.original_name or ''} {attrs.get('friendly_name') or ''}".lower()
                unit = str(attrs.get("unit_of_measurement") or "")
                dev_cls = str(attrs.get("device_class") or "").lower()

                if domain == "switch":
                    if tkey in ("power", "power_state") or any(k in key_hint for k in ("power", "alimentation", "marche")):
                        controls["power"] = eid
                        if val.lower() in ("on", "off"):
                            is_on = val.lower() == "on"
                    elif tkey == "child_lock" or any(k in key_hint for k in ("child_lock", "securite_enfant", "sécurité_enfant")):
                        controls["child_lock"] = eid
                        if val.lower() in ("on", "off"):
                            child_lock = val.lower() == "on"
                    elif tkey in ("remote_control", "smart_control") or any(k in key_hint for k in ("remote_control", "smart_control", "demarrage_a_distance", "démarrage_à_distance")):
                        if val.lower() in ("on", "off"):
                            remote_start_ready = val.lower() == "on"
                    continue

                if domain == "button":
                    if tkey in ("start", "resume") or any(k in key_hint for k in ("start", "demarrer", "démarrer", "resume", "play")):
                        controls["start"] = eid
                    elif tkey == "pause" or "pause" in key_hint:
                        controls["pause"] = eid
                    elif tkey in ("stop", "cancel") or any(k in key_hint for k in ("stop", "cancel", "arret", "arrêt")):
                        controls["stop"] = eid
                    continue

                if domain == "select":
                    opts = [str(o) for o in (attrs.get("options") or []) if o]
                    is_table02 = tkey == "washer_cycle_table_02"
                    if (
                        is_table02
                        or "cycle_table" in tkey
                        or tkey in ("course", "program", "cycle", "washer_cycle", "dryer_cycle")
                        or any(k in key_hint for k in ("course", "program", "cycle"))
                    ):
                        controls["program"] = eid
                        if is_table02:
                            mapped_opts: list[str] = []
                            for code in opts:
                                lbl = _WASHER_CYCLE_TABLE_02_FR.get(code.lower(), code)
                                mapped_opts.append(lbl)
                                prog_label_to_code[lbl] = code
                            if mapped_opts:
                                supported_options["program"] = mapped_opts
                            if val.lower() not in ("unknown", "unavailable", "none"):
                                program_name = _WASHER_CYCLE_TABLE_02_FR.get(val.lower(), val)
                        else:
                            if opts:
                                supported_options["program"] = opts
                            if val.lower() not in ("unknown", "unavailable", "none"):
                                program_name = val
                    elif tkey in ("wash_temperature", "water_temperature", "temperature") or any(k in key_hint for k in ("wash_temperature", "water_temperature", "temperature_de_lavage", "température")):
                        controls["option:temperature"] = eid
                        if opts:
                            supported_options["temperature"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            extra["temperature"] = val
                        t_val = _safe_float(val)
                        if t_val is not None:
                            target_temp = t_val
                    elif tkey in ("spin_speed", "spin_level") or any(k in key_hint for k in ("spin", "essorage")):
                        controls["option:spin_speed"] = eid
                        if opts:
                            supported_options["spin_speed"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            spin_speed = val
                            extra["spin_speed"] = val
                    elif tkey in ("dry_level", "dryness_level", "dryness") or any(k in key_hint for k in ("dry_level", "dryness", "séchage", "sechage")):
                        controls["option:dryness"] = eid
                        if opts:
                            supported_options["dryness"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            dryness_level = val
                            extra["dryness"] = val
                    elif tkey == "rinse_cycles" or any(k in key_hint for k in ("rinse", "rincage", "rinçage")):
                        controls["option:rinse_cycles"] = eid
                        if opts:
                            supported_options["rinse_cycles"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            extra["rinse_cycles"] = val
                    elif tkey == "soil_level" or any(k in key_hint for k in ("soil", "salissure")):
                        controls["option:soil_level"] = eid
                        if opts:
                            supported_options["soil_level"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            extra["soil_level"] = val
                    elif tkey in ("machine_state", "operating_state", "operation_state") or any(k in key_hint for k in ("machine_state", "etat_de_la_machine", "operating_state")):
                        controls["machine_state_select"] = eid
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            raw_machine_state = val
                    continue

                if domain == "binary_sensor":
                    if val.lower() not in ("on", "off"):
                        continue
                    bval = val.lower() == "on"
                    if tkey == "child_lock" or any(k in key_hint for k in ("child_lock", "securite_enfant", "sécurité_enfant")):
                        child_lock = bval
                    elif tkey in ("door", "door_lock", "door_open") or any(k in key_hint for k in ("door", "porte")):
                        door_open = bval if "lock" not in key_hint else (not bval)
                    elif tkey in ("remote_control", "smart_control") or any(k in key_hint for k in ("remote_control", "smart_control", "demarrage_a_distance", "démarrage_à_distance")):
                        remote_start_ready = bval
                    elif tkey == "detergent_low" or any(k in key_hint for k in ("detergent", "lessive")):
                        extra["detergent_status"] = "Bas" if bval else "OK"
                        consumables.append(
                            ConsumableItem(
                                key="detergent",
                                label="Lessive (Bas)" if bval else "Lessive (OK)",
                                remaining_pct=0 if bval else 100,
                                status="replace" if bval else "ok",
                            )
                        )
                    elif tkey == "softener_low" or any(k in key_hint for k in ("softener", "adoucissant")):
                        extra["softener_status"] = "Bas" if bval else "OK"
                        consumables.append(
                            ConsumableItem(
                                key="softener",
                                label="Adoucissant (Bas)" if bval else "Adoucissant (OK)",
                                remaining_pct=0 if bval else 100,
                                status="replace" if bval else "ok",
                            )
                        )
                    elif any(k in key_hint for k in ("error", "fault", "alarm")) and bval:
                        alerts.append(
                            ApplianceAlert(
                                code="localthings_alert",
                                severity="warning",
                                message=str(attrs.get("friendly_name") or "Alerte appareil"),
                            )
                        )
                    continue

                if domain == "sensor":
                    if val.lower() in ("unknown", "unavailable", "none", ""):
                        continue
                    # 1. Language-independent translation_key matching first
                    if tkey == "machine_state" or any(k in key_hint for k in ("machine_state", "etat_de_la_machine", "operating_state", "operation_state")):
                        raw_machine_state = val
                    elif tkey == "progress_percentage" or unit == "%":
                        p_val = _safe_float(val)
                        if p_val is not None and 0 <= p_val <= 100:
                            progress_pct = int(round(p_val))
                    elif tkey in ("progress", "job_state", "washer_job_state", "dryer_job_state") or any(k in key_hint for k in ("job_state", "jobstate", "phase", "cycle_state", "progression")):
                        # If numeric with no phase text, treat as %; otherwise it's the wash phase (wash/rinse/spin...)
                        if re.fullmatch(r"\d+(?:\.\d+)?", val.strip()):
                            p_val = _safe_float(val)
                            if p_val is not None and 0 <= p_val <= 100 and progress_pct is None:
                                progress_pct = int(round(p_val))
                        else:
                            raw_phase = val
                    elif tkey in ("completion_minutes", "remaining_time", "remaining_minutes") or any(k in key_hint for k in ("completion_minutes", "temps_avant_la_fin", "temps_restant", "remaining", "time_left")):
                        rem = _parse_remaining_seconds(val, unit or "min")
                        if rem is not None:
                            remaining_seconds = rem
                    elif tkey in ("finish_time", "completion_time") or any(k in key_hint for k in ("finish_time", "completion_time", "heure_de_fin", "fin_prevue", "fin_prévue")):
                        if remaining_seconds is None:
                            rem = _parse_remaining_seconds(val, unit)
                            if rem is not None:
                                remaining_seconds = rem
                    elif tkey in ("washer_cycle_table_02", "course", "program", "cycle") or any(k in key_hint for k in ("course", "program", "cycle")):
                        program_name = _WASHER_CYCLE_TABLE_02_FR.get(val.lower(), val) if tkey == "washer_cycle_table_02" else val
                    elif dev_cls == "energy" or unit.lower() in ("kwh", "wh"):
                        e_val = _safe_float(val)
                        if e_val is not None and e_val >= 0:
                            energy_kwh_total = round(e_val / 1000.0 if unit.lower() == "wh" else e_val, 3)
                    elif dev_cls == "power" or unit.lower() == "w":
                        pw = _safe_float(val)
                        # LocalThings firmware sometimes emits -500 W placeholder when unsupported
                        if pw is not None and pw >= 0:
                            power_w = round(pw, 1)
                    elif dev_cls == "temperature" or "°" in unit or tkey in ("wash_temperature", "water_temperature", "temperature", "current_temperature", "target_temperature"):
                        # Strict temperature check: never match French "temps_avant_la_fin"
                        tv = _safe_float(val)
                        if tv is not None:
                            if "target" in tkey or "wash" in tkey or "water" in tkey or "cible" in key_hint:
                                target_temp = tv
                            else:
                                current_temp = tv
                    elif tkey in ("spin_speed", "spin_level") or any(k in key_hint for k in ("spin", "essorage")):
                        spin_speed = val
                        extra["spin_speed"] = val
                    elif tkey in ("dry_level", "dryness_level") or any(k in key_hint for k in ("dry_level", "séchage", "sechage")):
                        dryness_level = val
                        extra["dryness"] = val
                    elif tkey == "rinse_cycles" or any(k in key_hint for k in ("rinse", "rincage", "rinçage")):
                        extra["rinse_cycles"] = val
                    elif tkey in ("alarm_code", "error_code") or any(k in key_hint for k in ("alarm", "error", "fault")):
                        if val.lower() not in ("0", "none", "no_error", "ok", "normal", ""):
                            alerts.append(
                                ApplianceAlert(
                                    code=val,
                                    severity="warning",
                                    message=f"Code alerte : {val}",
                                )
                            )

            norm_state = _normalize_machine_state(raw_machine_state, raw_phase, is_on)
            phase_fr = _translate_phase(raw_phase) or (
                "En cours" if norm_state == "running" else ("Terminé" if norm_state == "finished" else None)
            )
            if is_on is None:
                is_on = norm_state not in ("off",)
            if child_lock is not None and "child_lock" not in controls:
                extra["child_lock_readonly"] = True

            self._entity_map[native_id] = controls
            if prog_label_to_code:
                self._program_code_map[native_id] = prog_label_to_code

            results.append(
                ApplianceDevice(
                    uid=self.make_uid(native_id),
                    entry_id=self.entry_id,
                    native_id=native_id,
                    brand=self.brand_key,
                    brand_display=self.display_name,
                    adapter=type(self).__name__,
                    model=model,
                    name=dev_name,
                    category=category,
                    room=room,
                    connection_mode="local",
                    online=online,
                    state=norm_state,
                    program_name=program_name,
                    program_phase=phase_fr,
                    progress_pct=progress_pct,
                    remaining_seconds=remaining_seconds,
                    target_temp=target_temp,
                    current_temp=current_temp,
                    spin_speed=spin_speed,
                    dryness_level=dryness_level,
                    supports_power="power" in controls,
                    is_on=is_on,
                    supports_start_pause=any(k in controls for k in ("start", "pause", "machine_state_select")),
                    supports_stop=any(k in controls for k in ("stop", "machine_state_select")),
                    remote_start_ready=remote_start_ready,
                    child_lock=child_lock,
                    door_open=door_open,
                    supported_programs=supported_options.get("program", []),
                    supported_options={k: v for k, v in supported_options.items() if k != "program"},
                    power_w=power_w,
                    energy_kwh_total=energy_kwh_total,
                    consumables=consumables,
                    alerts=alerts,
                    extra=extra,
                )
            )

        return results

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        """Forward control commands to the underlying LocalThings Home Assistant entities."""
        if self.hass is None:
            return
        controls = self._entity_map.get(appliance_id) or {}
        p = params or {}

        if command in ("power_on", "power_off") and "power" in controls:
            svc = "turn_on" if command == "power_on" else "turn_off"
            await self.hass.services.async_call("switch", svc, {"entity_id": controls["power"]}, blocking=True)
            return
        if command == "start":
            if "start" in controls:
                await self.hass.services.async_call("button", "press", {"entity_id": controls["start"]}, blocking=True)
                return
            if "machine_state_select" in controls:
                await self.hass.services.async_call(
                    "select", "select_option", {"entity_id": controls["machine_state_select"], "option": "run"}, blocking=True
                )
                return
        if command == "pause":
            if "pause" in controls:
                await self.hass.services.async_call("button", "press", {"entity_id": controls["pause"]}, blocking=True)
                return
            if "machine_state_select" in controls:
                await self.hass.services.async_call(
                    "select", "select_option", {"entity_id": controls["machine_state_select"], "option": "pause"}, blocking=True
                )
                return
        if command == "stop":
            if "stop" in controls:
                await self.hass.services.async_call("button", "press", {"entity_id": controls["stop"]}, blocking=True)
                return
            if "machine_state_select" in controls:
                await self.hass.services.async_call(
                    "select", "select_option", {"entity_id": controls["machine_state_select"], "option": "stop"}, blocking=True
                )
                return
        if command in ("set_program", "select_program") and "program" in controls and p.get("program"):
            chosen = str(p["program"])
            code_map = self._program_code_map.get(appliance_id) or {}
            raw_opt = code_map.get(chosen, chosen)
            await self.hass.services.async_call(
                "select", "select_option", {"entity_id": controls["program"], "option": raw_opt}, blocking=True
            )
            return
        if command == "set_option":
            opt_key = str(p.get("option") or p.get("key") or "")
            opt_val = p.get("value")
            eid = controls.get(f"option:{opt_key}")
            if eid and opt_val is not None:
                await self.hass.services.async_call(
                    "select", "select_option", {"entity_id": eid, "option": str(opt_val)}, blocking=True
                )
                return
            raise AdapterConnectionError(
                f"Option '{opt_key}' non modifiable sur cet appareil LocalThings."
            )
        if command == "set_temperature":
            eid = controls.get("option:temperature")
            raw_t = p.get("temperature")
            if eid and raw_t is not None:
                st = self.hass.states.get(eid)
                opts = list((st.attributes or {}).get("options") or []) if st else []
                target_str = str(raw_t)
                matched = None
                for o in opts:
                    if str(o).strip().lower() == target_str.strip().lower():
                        matched = str(o)
                        break
                if matched is None:
                    # Match numeric temperature against labels like "40 °C", "40°C", "40"
                    t_num = _safe_float(target_str)
                    if t_num is not None:
                        for o in opts:
                            o_num = _safe_float(str(o))
                            if o_num is not None and abs(o_num - t_num) < 0.5:
                                matched = str(o)
                                break
                if matched is not None:
                    await self.hass.services.async_call(
                        "select", "select_option", {"entity_id": eid, "option": matched}, blocking=True
                    )
                    return
                raise AdapterConnectionError(
                    f"Température {raw_t}°C non disponible dans les options de l'appareil ({', '.join(opts) or 'aucune'})."
                )
            raise AdapterConnectionError(
                "Le réglage direct de la température n'est pas disponible sur cet appareil LocalThings."
            )
        if command == "set_child_lock":
            if "child_lock" in controls:
                svc = "turn_on" if bool(p.get("enabled", True)) else "turn_off"
                await self.hass.services.async_call(
                    "switch", svc, {"entity_id": controls["child_lock"]}, blocking=True
                )
                return
            raise AdapterConnectionError(
                "La sécurité enfants est en lecture seule sur cet appareil LocalThings."
            )
        raise AdapterConnectionError(
            f"Commande '{command}' non supportée sur cet appareil LocalThings."
        )
