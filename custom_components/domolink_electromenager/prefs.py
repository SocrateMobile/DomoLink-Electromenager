"""Persistent user preferences, HA sensor helpers, and sanitized diagnostics."""
from __future__ import annotations

from copy import deepcopy
import logging
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .models import ApplianceDevice

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}_user_prefs"

_SENSITIVE_KEY_TOKENS = (
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "auth",
    "cookie",
    "jwt",
    "session",
    "email",
    "login",
    "credential",
    "private",
)


def default_user_prefs() -> dict[str, Any]:
    """Return a fresh default preferences dictionary."""
    return {
        "plug_links": {},
        "volume_caps": {},
        "winter_devices": {},
        "notifications": {
            "enabled": False,
            "service": "",
            "on_finished": True,
            "on_alert": True,
        },
        "eco_sensors": {
            "solar_entity": "",
            "tariff_entity": "",
            "no_offpeak": False,
        },
    }


def merge_user_prefs(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Safely merge a partial preferences update into `base`."""
    merged = default_user_prefs()
    if isinstance(base, dict):
        merged["plug_links"] = dict(base.get("plug_links") or {})
        merged["volume_caps"] = dict(base.get("volume_caps") or {})
        merged["winter_devices"] = dict(base.get("winter_devices") or {})
        merged["notifications"].update(base.get("notifications") or {})
        merged["eco_sensors"].update(base.get("eco_sensors") or {})

    if not isinstance(patch, dict):
        return merged

    if isinstance(patch.get("plug_links"), dict):
        for uid, link in patch["plug_links"].items():
            if not link or (not link.get("power_entity") and not link.get("energy_entity")):
                merged["plug_links"].pop(str(uid), None)
            else:
                merged["plug_links"][str(uid)] = {
                    "power_entity": str(link.get("power_entity") or "").strip(),
                    "energy_entity": str(link.get("energy_entity") or "").strip(),
                }

    if isinstance(patch.get("volume_caps"), dict):
        for uid, cap in patch["volume_caps"].items():
            if cap is None or cap == "" or int(cap) >= 100:
                merged["volume_caps"].pop(str(uid), None)
            else:
                merged["volume_caps"][str(uid)] = max(10, min(100, int(cap)))

    if isinstance(patch.get("winter_devices"), dict):
        for uid, enabled in patch["winter_devices"].items():
            if enabled:
                merged["winter_devices"][str(uid)] = True
            else:
                merged["winter_devices"].pop(str(uid), None)

    if isinstance(patch.get("notifications"), dict):
        n = patch["notifications"]
        if "enabled" in n:
            merged["notifications"]["enabled"] = bool(n["enabled"])
        if "service" in n:
            merged["notifications"]["service"] = str(n["service"] or "").strip()
        if "on_finished" in n:
            merged["notifications"]["on_finished"] = bool(n["on_finished"])
        if "on_alert" in n:
            merged["notifications"]["on_alert"] = bool(n["on_alert"])

    if isinstance(patch.get("eco_sensors"), dict):
        e = patch["eco_sensors"]
        if "solar_entity" in e:
            merged["eco_sensors"]["solar_entity"] = str(e["solar_entity"] or "").strip()
        if "tariff_entity" in e:
            merged["eco_sensors"]["tariff_entity"] = str(e["tariff_entity"] or "").strip()
        if "no_offpeak" in e:
            merged["eco_sensors"]["no_offpeak"] = bool(e["no_offpeak"])

    return merged


async def async_load_user_prefs(hass: HomeAssistant) -> dict[str, Any]:
    """Load persisted user preferences into hass.data[DOMAIN]['user_prefs']."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if "user_prefs" in domain_data:
        return domain_data["user_prefs"]

    prefs = default_user_prefs()
    try:
        from homeassistant.helpers.storage import Store  # noqa: PLC0415

        store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        domain_data["prefs_store"] = store
        stored = await store.async_load()
        if isinstance(stored, dict):
            prefs = merge_user_prefs(prefs, stored)
    except Exception as err:  # pragma: no cover - defensive for minimal mocks
        _LOGGER.debug("Using in-memory user_prefs (Store unavailable): %s", err)

    domain_data["user_prefs"] = prefs
    return prefs


async def async_save_user_prefs(
    hass: HomeAssistant, patch: dict[str, Any]
) -> dict[str, Any]:
    """Merge and persist user preferences."""
    current = await async_load_user_prefs(hass)
    updated = merge_user_prefs(current, patch)
    domain_data = hass.data.setdefault(DOMAIN, {})
    domain_data["user_prefs"] = updated
    store = domain_data.get("prefs_store")
    if store is not None:
        try:
            await store.async_save(updated)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.warning("Failed to persist user_prefs: %s", err)
    return updated


def get_cached_user_prefs(hass: HomeAssistant) -> dict[str, Any]:
    """Synchronously return cached user preferences (or defaults)."""
    domain_data = hass.data.get(DOMAIN, {})
    prefs = domain_data.get("user_prefs")
    return prefs if isinstance(prefs, dict) else default_user_prefs()


def _redact_value(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in _SENSITIVE_KEY_TOKENS):
                out[k] = "***REDACTED***"
            else:
                out[k] = _redact_value(v)
        return out
    if isinstance(obj, list):
        return [_redact_value(i) for i in obj]
    return obj


def sanitize_diagnostics(device: ApplianceDevice) -> dict[str, Any]:
    """Return an anonymized, support-ready JSON diagnostic snapshot of a device."""
    raw = deepcopy(device.to_dict())
    raw["entry_id"] = "***REDACTED***"
    raw["native_id"] = (
        f"{str(raw.get('native_id', ''))[:4]}***" if raw.get("native_id") else ""
    )
    return _redact_value(raw)


def read_numeric_state(hass: HomeAssistant, entity_id: str) -> float | None:
    """Safely read a numeric HA entity state."""
    if not entity_id:
        return None
    states = getattr(hass, "states", None)
    if states is None or not hasattr(states, "get"):
        return None
    st = states.get(entity_id)
    if st is None:
        return None
    val = getattr(st, "state", None)
    if val in (None, "", "unknown", "unavailable"):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def collect_ha_helpers(hass: HomeAssistant) -> dict[str, Any]:
    """Collect available notify services and power/energy/solar/tariff sensors for UI selectors."""
    notify_services: list[str] = []
    power_sensors: list[dict[str, str]] = []
    energy_sensors: list[dict[str, str]] = []
    eco_candidates: list[dict[str, str]] = []

    services = getattr(hass, "services", None)
    if services is not None and hasattr(services, "async_services"):
        try:
            all_srv = services.async_services()
            notify_map = all_srv.get("notify") or {}
            notify_services = sorted(f"notify.{name}" for name in notify_map.keys())
        except Exception:
            pass

    states = getattr(hass, "states", None)
    if states is not None and hasattr(states, "async_all"):
        try:
            for st in states.async_all("sensor"):
                eid = str(getattr(st, "entity_id", ""))
                attrs = getattr(st, "attributes", {}) or {}
                dclass = str(attrs.get("device_class") or "").lower()
                unit = str(attrs.get("unit_of_measurement") or "")
                fname = str(attrs.get("friendly_name") or eid)
                item = {"entity_id": eid, "name": fname}
                if dclass == "power" or unit in ("W", "kW"):
                    power_sensors.append(item)
                if dclass == "energy" or unit in ("kWh", "Wh"):
                    energy_sensors.append(item)
                low = f"{eid} {fname}".lower()
                if any(
                    k in low
                    for k in ("solar", "solaire", "pv", "surplus", "tempo", "hc", "hp", "tarif", "heures_creuses", "edf")
                ):
                    eco_candidates.append(item)
        except Exception:
            pass

    return {
        "notify_services": notify_services[:50],
        "power_sensors": sorted(power_sensors, key=lambda x: x["name"].lower())[:120],
        "energy_sensors": sorted(energy_sensors, key=lambda x: x["name"].lower())[:120],
        "eco_candidates": sorted(eco_candidates, key=lambda x: x["name"].lower())[:80],
    }
