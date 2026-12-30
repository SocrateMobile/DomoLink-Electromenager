"""Predictive Cold-Chain & Thermal Drift Monitor for refrigerators, freezers & wine coolers.

Detects both:
1. Short-term rapid anomalies (2h window):
   - Rapid warming (>= +3.0°C): door left ajar, compressor failure, sudden breakdown.
   - Rapid drop (<= -3.0°C, ignored during Super Cool/Freeze): thermostat stuck, frost risk.
2. Long-term progressive drift (24h vs 2-7d baseline, or sustained 24h offset vs target):
   - Progressive warming (>= +2.0°C): coolant leak, worn door seal, failing compressor.
   - Progressive cooling (<= -2.0°C): drifting sensor or thermostat.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .models import ApplianceAlert, ApplianceCategory, ApplianceDevice

_LOGGER = logging.getLogger(__name__)

COLD_STORAGE_VERSION = 1
COLD_STORAGE_KEY = f"{DOMAIN}_cold_history"

SAMPLE_MIN_INTERVAL_S = 600  # 1 point every 10 minutes max per zone
RETENTION_SECONDS = 7 * 86400  # 7 days rolling window
SHORT_WINDOW_S = 2 * 3600  # 2 hours display window
RECENT_AVG_WINDOW_S = 3600  # 60 minutes rolling average (filters defrost spikes & compressor cycles)
BASELINE_SHORT_WINDOW_S = 6 * 3600  # 1h..6h prior baseline for short-term comparison
RECENT_LONG_WINDOW_S = 24 * 3600  # Last 24h average
RAPID_DELTA_THRESHOLD = 3.5  # °C rolling-average shift
RAPID_DROP_THRESHOLD = 4.0  # °C rolling-average drop (fridges only)
LONG_DRIFT_THRESHOLD = 2.0  # °C sustained shift vs baseline or target


class ColdChainMonitor:
    """Tracks per-zone temperature history and detects rapid & progressive anomalies."""

    def __init__(self, initial_history: dict[str, Any] | None = None) -> None:
        # Structure: { uid: { zone_name: [[epoch_int, temp_float], ...] } }
        self._history: dict[str, dict[str, list[list[float]]]] = {}
        if isinstance(initial_history, dict):
            for uid, zmap in initial_history.items():
                if isinstance(zmap, dict):
                    self._history[str(uid)] = {
                        str(zn): [
                            [float(pt[0]), float(pt[1])]
                            for pt in pts
                            if isinstance(pt, (list, tuple)) and len(pt) == 2
                        ]
                        for zn, pts in zmap.items()
                        if isinstance(pts, list)
                    }
        self._dirty = False

    @property
    def dirty(self) -> bool:
        return self._dirty

    def export_state(self) -> dict[str, dict[str, list[list[float]]]]:
        self._dirty = False
        return self._history

    def _extract_zone_readings(self, device: ApplianceDevice) -> list[dict[str, Any]]:
        """Extract normalized (name, temp, target) list for a refrigeration device."""
        readings: list[dict[str, Any]] = []
        raw_zones = device.extra.get("zones") if isinstance(device.extra, dict) else None
        if isinstance(raw_zones, list):
            for idx, z in enumerate(raw_zones):
                if not isinstance(z, dict):
                    continue
                cur = z.get("current_temp")
                tgt = z.get("target_temp")
                # Prefer real measured temperature; fall back to target only if no real temp exists
                val = cur if cur is not None else None
                if val is None:
                    continue
                try:
                    fval = float(val)
                except (TypeError, ValueError):
                    continue
                if fval == -40.0:
                    continue
                name = str(z.get("name") or f"Zone {idx + 1}")
                ftgt = float(tgt) if tgt is not None else None
                readings.append({"name": name, "temp": fval, "target": ftgt})

        if not readings and device.current_temp is not None:
            try:
                fval = float(device.current_temp)
                if fval != -40.0:
                    readings.append(
                        {
                            "name": "Compartiment principal",
                            "temp": fval,
                            "target": float(device.target_temp)
                            if device.target_temp is not None
                            else None,
                        }
                    )
            except (TypeError, ValueError):
                pass
        return readings

    @staticmethod
    def _is_super_mode_active(device: ApplianceDevice) -> bool:
        extra = device.extra if isinstance(device.extra, dict) else {}
        modes = extra.get("modes") if isinstance(extra.get("modes"), dict) else {}
        props = extra.get("properties") if isinstance(extra.get("properties"), dict) else {}
        for src in (extra, modes, props):
            for k in (
                "super_cool",
                "super_freeze",
                "SuperCool",
                "SuperFreeze",
                "SuperFrost",
                "fast_cooling",
                "fast_freezing",
            ):
                v = src.get(k)
                if v is True or str(v).lower() in ("true", "1", "on"):
                    return True
        return False

    def record_and_analyze(
        self, device: ApplianceDevice, now_ts: float | None = None
    ) -> tuple[list[ApplianceAlert], dict[str, Any]]:
        """Record new temperature samples and return (new_alerts, cold_health_summary)."""
        if device.category != ApplianceCategory.REFRIGERATION or not device.online:
            return [], {}

        now = float(now_ts if now_ts is not None else time.time())
        readings = self._extract_zone_readings(device)
        if not readings:
            return [], {}

        super_active = self._is_super_mode_active(device)
        uid_hist = self._history.setdefault(device.uid, {})
        alerts: list[ApplianceAlert] = []
        zone_summaries: list[dict[str, Any]] = []
        overall_status = "ok"

        for r in readings:
            zname = r["name"]
            temp = r["temp"]
            target = r["target"]
            pts = uid_hist.setdefault(zname, [])

            # Prune samples older than 7 days
            cutoff = now - RETENTION_SECONDS
            if pts and pts[0][0] < cutoff:
                pts[:] = [p for p in pts if p[0] >= cutoff]
                self._dirty = True

            # Append sample (throttled to 10 min unless temp changed significantly >= 1°C)
            if (
                not pts
                or (now - pts[-1][0]) >= SAMPLE_MIN_INTERVAL_S
                or abs(temp - pts[-1][1]) >= 1.0
            ):
                pts.append([round(now), round(temp, 2)])
                self._dirty = True

            # 1. Short-term (rolling 60-min average vs prior 1h-4h baseline)
            # Filters normal compressor hysteresis (-18°C..-23°C) and brief defrost spikes (-6°C).
            short_pts = [p for p in pts if p[0] >= now - SHORT_WINDOW_S]
            recent_pts = [p for p in pts if p[0] >= now - RECENT_AVG_WINDOW_S]
            earlier_pts = [
                p
                for p in pts
                if (now - BASELINE_SHORT_WINDOW_S) <= p[0] < (now - RECENT_AVG_WINDOW_S)
            ]

            delta_2h: float | None = None
            recent_avg: float | None = None
            earlier_avg: float | None = None
            if recent_pts and earlier_pts:
                recent_avg = sum(p[1] for p in recent_pts) / len(recent_pts)
                earlier_avg = sum(p[1] for p in earlier_pts) / len(earlier_pts)
                delta_2h = round(recent_avg - earlier_avg, 1)
            elif len(short_pts) >= 2:
                delta_2h = round(short_pts[-1][1] - short_pts[0][1], 1)

            zone_status = "ok"
            slug = zname.lower().replace(" ", "_").replace("é", "e")
            is_freezer = (
                (target is not None and target <= -5.0)
                or "cong" in slug
                or "freez" in slug
            )

            # Sustained warming check: require >= 3 samples spanning >= 30 min in recent window
            # and >= 2 samples in prior baseline so transient defrost peaks never alert.
            recent_span_s = (
                (recent_pts[-1][0] - recent_pts[0][0]) if len(recent_pts) >= 2 else 0.0
            )
            has_sustained_window = (
                recent_avg is not None
                and earlier_avg is not None
                and len(recent_pts) >= 3
                and len(earlier_pts) >= 2
                and recent_span_s >= 1800
            )
            last_3_vals = [p[1] for p in recent_pts[-3:]] if len(recent_pts) >= 3 else []

            if has_sustained_window and delta_2h is not None and delta_2h >= RAPID_DELTA_THRESHOLD:
                # Verify temperature is genuinely above target (or sustained well above baseline)
                if target is not None:
                    warm_margin = 5.0 if is_freezer else 3.5
                    floor_margin = 3.0 if is_freezer else 2.0
                    is_real_warming = (
                        recent_avg >= target + warm_margin
                        and min(last_3_vals) >= target + floor_margin
                    )
                    is_critical = recent_avg >= target + (8.0 if is_freezer else 6.0)
                else:
                    is_real_warming = (
                        delta_2h >= 4.0
                        and (min(last_3_vals) - earlier_avg) >= 3.0
                    )
                    is_critical = delta_2h >= 6.0

                if is_real_warming:
                    sev = "critical" if is_critical else "warning"
                    zone_status = sev
                    if sev == "critical" or overall_status == "ok":
                        overall_status = sev
                    alerts.append(
                        ApplianceAlert(
                            code=f"cold_rapid_warming_{slug}",
                            severity=sev,
                            message=(
                                f"{zname} : perte de froid prolongée (+{delta_2h}°C sur moy. 1h, "
                                f"moy. {round(recent_avg, 1)}°C"
                                + (f" vs cible {target}°C" if target is not None else "")
                                + ") — vérifiez la porte ou le compresseur."
                            ),
                        )
                    )
            elif (
                has_sustained_window
                and not is_freezer
                and not super_active
                and delta_2h is not None
                and delta_2h <= -RAPID_DROP_THRESHOLD
                and (max(last_3_vals) - earlier_avg) <= -3.0
            ):
                zone_status = "warning"
                if overall_status == "ok":
                    overall_status = "warning"
                alerts.append(
                    ApplianceAlert(
                        code=f"cold_rapid_drop_{slug}",
                        severity="warning",
                        message=(
                            f"{zname} : chute prolongée de température ({delta_2h}°C sur moy. 1h, "
                            f"actuellement {temp}°C) — risque de gel / sonde bloquée."
                        ),
                    )
                )

            # 2. Long-term (24h vs 2-7d baseline, or sustained 24h drift vs target)
            recent_24h = [p[1] for p in pts if p[0] >= now - RECENT_LONG_WINDOW_S]
            baseline_pts = [p[1] for p in pts if p[0] < now - RECENT_LONG_WINDOW_S]
            avg_24h = round(sum(recent_24h) / len(recent_24h), 1) if recent_24h else temp
            delta_long: float | None = None

            if len(recent_24h) >= 6 and len(baseline_pts) >= 6:
                baseline_avg = sum(baseline_pts) / len(baseline_pts)
                delta_long = round(avg_24h - baseline_avg, 1)
                if delta_long >= LONG_DRIFT_THRESHOLD:
                    if zone_status == "ok":
                        zone_status = "warning"
                    if overall_status == "ok":
                        overall_status = "warning"
                    alerts.append(
                        ApplianceAlert(
                            code=f"cold_long_term_warming_{slug}",
                            severity="warning",
                            message=(
                                f"{zname} : dérive lente vers le chaud (+{delta_long}°C sur 7j, "
                                f"moy. 24h {avg_24h}°C) — panne progressive possible (joint, gaz, compresseur)."
                            ),
                        )
                    )
                elif delta_long <= -LONG_DRIFT_THRESHOLD and not super_active:
                    if zone_status == "ok":
                        zone_status = "warning"
                    if overall_status == "ok":
                        overall_status = "warning"
                    alerts.append(
                        ApplianceAlert(
                            code=f"cold_long_term_drop_{slug}",
                            severity="warning",
                            message=(
                                f"{zname} : dérive lente vers le froid ({delta_long}°C sur 7j, "
                                f"moy. 24h {avg_24h}°C) — thermostat ou sonde en dérive."
                            ),
                        )
                    )
            elif target is not None and len(recent_24h) >= 6:
                offset = round(avg_24h - target, 1)
                if abs(offset) >= LONG_DRIFT_THRESHOLD + 1.0:
                    delta_long = offset
                    if offset > 0:
                        if zone_status == "ok":
                            zone_status = "warning"
                        if overall_status == "ok":
                            overall_status = "warning"
                        alerts.append(
                            ApplianceAlert(
                                code=f"cold_target_drift_warm_{slug}",
                                severity="warning",
                                message=(
                                    f"{zname} : moyenne 24h ({avg_24h}°C) supérieure de +{offset}°C "
                                    f"à la cible ({target}°C) — perte d'efficacité froid."
                                ),
                            )
                        )
                    elif not super_active:
                        if zone_status == "ok":
                            zone_status = "warning"
                        if overall_status == "ok":
                            overall_status = "warning"
                        alerts.append(
                            ApplianceAlert(
                                code=f"cold_target_drift_cold_{slug}",
                                severity="warning",
                                message=(
                                    f"{zname} : moyenne 24h ({avg_24h}°C) inférieure de {offset}°C "
                                    f"à la cible ({target}°C) — sur-refroidissement prolongé."
                                ),
                            )
                        )

            # Downsample up to 36 points for sparkline UI
            step = max(1, len(pts) // 36)
            spark = [p[1] for p in pts[::step]][-36:]
            if pts and (not spark or spark[-1] != pts[-1][1]):
                spark.append(pts[-1][1])

            zone_summaries.append(
                {
                    "name": zname,
                    "current": temp,
                    "target": target,
                    "avg_24h": avg_24h,
                    "delta_2h": delta_2h,
                    "delta_long": delta_long,
                    "samples_count": len(pts),
                    "status": zone_status,
                    "sparkline": spark,
                }
            )

        return alerts, {
            "status": overall_status,
            "zones": zone_summaries,
        }


async def async_get_cold_monitor(hass: HomeAssistant) -> ColdChainMonitor:
    """Return singleton ColdChainMonitor backed by HA Store."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if "cold_monitor" in domain_data:
        return domain_data["cold_monitor"]

    initial: dict[str, Any] | None = None
    try:
        from homeassistant.helpers.storage import Store  # noqa: PLC0415

        store = Store(hass, COLD_STORAGE_VERSION, COLD_STORAGE_KEY)
        domain_data["cold_store"] = store
        loaded = await store.async_load()
        if isinstance(loaded, dict):
            initial = loaded
    except Exception as err:  # pragma: no cover - defensive for minimal mocks
        _LOGGER.debug("Using in-memory ColdChainMonitor (Store unavailable): %s", err)

    monitor = ColdChainMonitor(initial)
    domain_data["cold_monitor"] = monitor
    return monitor


async def async_persist_cold_monitor(hass: HomeAssistant) -> None:
    """Persist ColdChainMonitor history if dirty."""
    domain_data = hass.data.get(DOMAIN, {})
    monitor: ColdChainMonitor | None = domain_data.get("cold_monitor")
    store = domain_data.get("cold_store")
    if monitor is not None and store is not None and monitor.dirty:
        try:
            await store.async_save(monitor.export_state())
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Failed to persist cold history: %s", err)
