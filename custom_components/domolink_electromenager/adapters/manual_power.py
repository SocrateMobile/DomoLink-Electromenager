"""Manual / non-connected appliance adapter backed by a Home Assistant power sensor.

Allows any non-smart appliance (induction hob, older washer/dryer, pool pump,
coffee machine, etc.) to appear in DomoLink Électroménager using an existing HA
power sensor (W), optional energy sensor (kWh), and optional power switch.
"""
from __future__ import annotations

import time
from typing import Any

from ..models import ApplianceCategory, ApplianceDevice
from .base import AdapterConnectionError, BaseApplianceAdapter


def _read_float(hass: Any, entity_id: str | None) -> float | None:
    if not hass or not entity_id:
        return None
    st = hass.states.get(entity_id)
    if st is None:
        return None
    raw = str(st.state or "").strip().lower()
    if raw in ("", "unknown", "unavailable", "none", "nan"):
        return None
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return None


class ManualPowerAdapter(BaseApplianceAdapter):
    """Virtual local appliance driven by a Home Assistant power sensor."""

    brand_key = "manual_power"
    display_name = "Appareil manuel"
    supports_local = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._cycle_start_ts: float | None = None
        self._was_running: bool = False
        self._finished_at_ts: float | None = None

    async def async_authenticate(self) -> dict[str, Any] | None:
        """Validate that the configured power sensor exists in Home Assistant."""
        power_entity = str(self.config.get("power_entity") or "").strip()
        if not power_entity:
            raise AdapterConnectionError(
                "Veuillez sélectionner un capteur de puissance Home Assistant."
            )
        if self.hass is not None and self.hass.states.get(power_entity) is None:
            raise AdapterConnectionError(
                f"Capteur de puissance introuvable dans Home Assistant : {power_entity}"
            )
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        """Compute live running/idle/finished state from the configured HA power sensor."""
        name = str(self.config.get("device_name") or "Appareil manuel").strip()
        raw_cat = str(self.config.get("category") or ApplianceCategory.OTHER.value)
        try:
            category = ApplianceCategory(raw_cat)
        except ValueError:
            category = ApplianceCategory.OTHER
        room = str(self.config.get("room") or "").strip() or None
        power_entity = str(self.config.get("power_entity") or "").strip()
        energy_entity = str(self.config.get("energy_entity") or "").strip() or None
        switch_entity = str(self.config.get("switch_entity") or "").strip() or None
        try:
            threshold_w = max(0.5, float(self.config.get("power_threshold_w", 15.0)))
        except (TypeError, ValueError):
            threshold_w = 15.0

        power_w = _read_float(self.hass, power_entity)
        energy_kwh = _read_float(self.hass, energy_entity)
        online = power_w is not None

        switch_is_on: bool | None = None
        if switch_entity and self.hass is not None:
            sw_st = self.hass.states.get(switch_entity)
            if sw_st is not None and str(sw_st.state).lower() in ("on", "off"):
                switch_is_on = str(sw_st.state).lower() == "on"

        now_ts = time.monotonic()
        elapsed_seconds: int | None = None
        if not online:
            state = "offline"
            phase = "Hors ligne"
            is_on: bool | None = False
        elif power_w is not None and power_w >= threshold_w:
            if not self._was_running:
                self._cycle_start_ts = now_ts
                self._finished_at_ts = None
            self._was_running = True
            state = "running"
            phase = f"En marche ({round(power_w, 1)} W)"
            is_on = True
            if self._cycle_start_ts is not None:
                elapsed_seconds = max(0, int(now_ts - self._cycle_start_ts))
        else:
            if self._was_running:
                self._was_running = False
                self._cycle_start_ts = None
                self._finished_at_ts = now_ts
            # Show "finished" for 15 minutes after power drops below threshold
            if self._finished_at_ts is not None and (now_ts - self._finished_at_ts) < 900.0:
                state = "finished"
                phase = "Terminé"
                is_on = switch_is_on if switch_is_on is not None else False
            elif switch_is_on is False:
                state = "off"
                phase = "Éteint"
                is_on = False
            else:
                state = "idle"
                phase = "Arrêté"
                is_on = switch_is_on if switch_is_on is not None else False

        native_id = f"manual_{self.entry_id}"
        return [
            ApplianceDevice(
                uid=self.make_uid(native_id),
                entry_id=self.entry_id,
                native_id=native_id,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=type(self).__name__,
                model="Capteur de puissance HA",
                name=name,
                category=category,
                room=room,
                connection_mode="local",
                online=online,
                state=state,
                program_phase=phase,
                elapsed_seconds=elapsed_seconds,
                supports_power=bool(switch_entity),
                is_on=is_on,
                power_w=round(power_w, 1) if power_w is not None else None,
                energy_kwh_total=round(energy_kwh, 3) if energy_kwh is not None else None,
                extra={
                    "power_entity": power_entity,
                    "energy_entity": energy_entity,
                    "switch_entity": switch_entity,
                    "power_threshold_w": threshold_w,
                },
            )
        ]

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        """Toggle optional linked power switch if configured."""
        switch_entity = str(self.config.get("switch_entity") or "").strip()
        if not switch_entity or self.hass is None:
            return
        if command in ("power_on", "power_off"):
            svc = "turn_on" if command == "power_on" else "turn_off"
            domain = switch_entity.split(".", 1)[0] if "." in switch_entity else "switch"
            await self.hass.services.async_call(
                domain, svc, {"entity_id": switch_entity}, blocking=True
            )
