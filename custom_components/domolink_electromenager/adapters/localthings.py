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

from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice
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
    # ISO timestamp (e.g. completion_time = "2026-12-30T16:45:00+00:00")
    if "T" in s and ("-" in s):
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
    if any(k in blob for k in ("washer", "dryer", "laundry", "lave-linge", "lave_linge", "seche", "sèche", "spin", "rinse")):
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
            consumables = []
            supported_options: dict[str, list[str]] = {}
            extra: dict[str, Any] = {"source": "localthings"}
            controls: dict[str, str] = {}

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
                key_hint = f"{eid} {ent.original_name or ''} {attrs.get('friendly_name') or ''}".lower()
                unit = str(attrs.get("unit_of_measurement") or "")
                dev_cls = str(attrs.get("device_class") or "").lower()

                if domain == "switch":
                    if any(k in key_hint for k in ("power", "alimentation", "marche")):
                        controls["power"] = eid
                        if val.lower() in ("on", "off"):
                            is_on = val.lower() == "on"
                    elif any(k in key_hint for k in ("child_lock", "sécurité_enfant")):
                        controls["child_lock"] = eid
                        if val.lower() in ("on", "off"):
                            child_lock = val.lower() == "on"
                    elif any(k in key_hint for k in ("remote", "smart_control")):
                        if val.lower() in ("on", "off"):
                            remote_start_ready = val.lower() == "on"
                    continue

                if domain == "button":
                    if any(k in key_hint for k in ("start", "démarrer", "resume", "play")):
                        controls["start"] = eid
                    elif "pause" in key_hint:
                        controls["pause"] = eid
                    elif any(k in key_hint for k in ("stop", "cancel", "arrêt")):
                        controls["stop"] = eid
                    continue

                if domain == "select":
                    opts = [str(o) for o in (attrs.get("options") or []) if o]
                    if any(k in key_hint for k in ("course", "program", "cycle")):
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            program_name = val
                        controls["program"] = eid
                        if opts:
                            supported_options["program"] = opts
                    elif any(k in key_hint for k in ("temp", "temperature")):
                        controls["option:temperature"] = eid
                        if opts:
                            supported_options["temperature"] = opts
                        t_val = _safe_float(val)
                        if t_val is not None:
                            target_temp = t_val
                    elif any(k in key_hint for k in ("spin", "essorage")):
                        controls["option:spin_speed"] = eid
                        if opts:
                            supported_options["spin_speed"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            spin_speed = val
                    elif any(k in key_hint for k in ("dry", "séchage", "sechage")):
                        controls["option:dryness"] = eid
                        if opts:
                            supported_options["dryness"] = opts
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            dryness_level = val
                    elif any(k in key_hint for k in ("soil", "rinse", "salissure")):
                        opt_k = "soil_level" if "soil" in key_hint or "salissure" in key_hint else "rinse_cycles"
                        controls[f"option:{opt_k}"] = eid
                        if opts:
                            supported_options[opt_k] = opts
                    elif any(k in key_hint for k in ("machine_state", "operating_state", "operation")):
                        controls["machine_state_select"] = eid
                        if val.lower() not in ("unknown", "unavailable", "none"):
                            raw_machine_state = val
                    continue

                if domain == "binary_sensor":
                    if val.lower() not in ("on", "off"):
                        continue
                    bval = val.lower() == "on"
                    if any(k in key_hint for k in ("child_lock", "sécurité_enfant")):
                        child_lock = bval
                    elif any(k in key_hint for k in ("door", "porte")):
                        door_open = bval if "lock" not in key_hint else (not bval)
                    elif any(k in key_hint for k in ("remote", "smart_control")):
                        remote_start_ready = bval
                    elif any(k in key_hint for k in ("detergent", "lessive")):
                        consumables.append(
                            self.build_consumable("detergent", "Lessive", 5 if bval else 80)
                        )
                    elif any(k in key_hint for k in ("softener", "adoucissant")):
                        consumables.append(
                            self.build_consumable("softener", "Adoucissant", 5 if bval else 80)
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
                    if any(k in key_hint for k in ("progress", "avancement", "pourcentage")) or unit == "%":
                        p_val = _safe_float(val)
                        if p_val is not None and 0 <= p_val <= 100:
                            progress_pct = int(round(p_val))
                    elif any(k in key_hint for k in ("remaining", "time_left", "temps_restant")):
                        rem = _parse_remaining_seconds(val, unit)
                        if rem is not None:
                            remaining_seconds = rem
                    elif any(k in key_hint for k in ("completion_time", "finish_time", "fin_prevue", "fin_prévue")):
                        if remaining_seconds is None:
                            rem = _parse_remaining_seconds(val, unit)
                            if rem is not None:
                                remaining_seconds = rem
                    elif any(k in key_hint for k in ("job_state", "jobstate", "phase", "cycle_state", "washer_job", "dryer_job")):
                        raw_phase = val
                    elif any(k in key_hint for k in ("machine_state", "operating_state", "operation_state", "status")):
                        raw_machine_state = val
                    elif any(k in key_hint for k in ("course", "program", "cycle")):
                        program_name = val
                    elif dev_cls == "energy" or unit.lower() in ("kwh", "wh"):
                        e_val = _safe_float(val)
                        if e_val is not None and e_val >= 0:
                            energy_kwh_total = round(e_val / 1000.0 if unit.lower() == "wh" else e_val, 3)
                    elif dev_cls == "power" or unit.lower() == "w":
                        pw = _safe_float(val)
                        # LocalThings firmware sometimes emits -500 W placeholder when unsupported
                        if pw is not None and pw >= 0:
                            power_w = round(pw, 1)
                    elif dev_cls == "temperature" or "temp" in key_hint:
                        tv = _safe_float(val)
                        if tv is not None:
                            if "target" in key_hint or "water" in key_hint or "cible" in key_hint:
                                target_temp = tv
                            else:
                                current_temp = tv
                    elif any(k in key_hint for k in ("spin", "essorage")):
                        spin_speed = val
                    elif any(k in key_hint for k in ("dry", "séchage", "sechage")):
                        dryness_level = val
                    elif any(k in key_hint for k in ("alarm", "error", "fault")):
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

            self._entity_map[native_id] = controls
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
        if command == "select_program" and "program" in controls and p.get("program"):
            await self.hass.services.async_call(
                "select", "select_option", {"entity_id": controls["program"], "option": str(p["program"])}, blocking=True
            )
            return
        if command == "set_option":
            opt_key = str(p.get("key") or "")
            opt_val = p.get("value")
            eid = controls.get(f"option:{opt_key}")
            if eid and opt_val is not None:
                await self.hass.services.async_call(
                    "select", "select_option", {"entity_id": eid, "option": str(opt_val)}, blocking=True
                )
                return
