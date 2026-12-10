from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime

    from src.bems.core.domain import BatteryProfile, BatteryState, BemsPowerSample
    from src.config.config import BemsControlConfig, BemsDeviceConfig

logger = logging.getLogger(__name__)


class MinSocRecovery:
    """Stateful min-SOC recovery: fixed-power recharge until min SOC + small hold."""

    def __init__(self) -> None:
        self.active: dict[str, bool] = {}
        self.reached_min_at: dict[str, datetime] = {}
        self._last_solar_seen_at: datetime | None = None

    def clear(self) -> None:
        """Forget all recovery state (used when feature is disabled by config)."""
        self.active.clear()
        self.reached_min_at.clear()

    def reset(self, device_id: str, *, forget: bool = False) -> None:
        if forget:
            self.active.pop(device_id, None)
        else:
            self.active[device_id] = False
        self.reached_min_at.pop(device_id, None)

    def apply(  # noqa: PLR0913 - explicit inputs keep the safety rule readable.
        self,
        *,
        device_id: str,
        device: BemsDeviceConfig,
        sample: BemsPowerSample,
        state: BatteryState,
        profile: BatteryProfile,
        normal_setpoint_w: float,
        timestamp: datetime,
        control: BemsControlConfig,
    ) -> float:
        """Recharge below-min SOC with fixed power, but never during/near solar charging."""
        if self._blocked(
            device_id=device_id,
            sample=sample,
            state=state,
            normal_setpoint_w=normal_setpoint_w,
            timestamp=timestamp,
            control=control,
        ):
            return normal_setpoint_w

        min_soc = profile.min_soc_percent
        trigger_soc = min_soc - control.min_soc_recovery_threshold_percent
        is_active = self.active.get(device_id, False)
        if not is_active:
            if not self._should_start(state=state, trigger_soc=trigger_soc, timestamp=timestamp, control=control):
                return normal_setpoint_w
            self.active[device_id] = True
            self.reached_min_at.pop(device_id, None)
            logger.info(
                "BEMS min-SOC recovery activated for %s (soc=%.2f%% trigger<=%.2f%% target=%.2f%%)",
                device_id,
                state.soc_percent,
                trigger_soc,
                min_soc,
            )

        bounded_power_w = self._bounded_power_w(device, profile, control)
        if bounded_power_w <= 0:
            self.reset(device_id)
            return normal_setpoint_w

        if state.soc_percent < min_soc:
            self.reached_min_at.pop(device_id, None)
            return bounded_power_w

        reached_at = self.reached_min_at.get(device_id)
        if reached_at is None:
            self.reached_min_at[device_id] = timestamp
            logger.info(
                "BEMS min-SOC recovery reached min SOC for %s (soc=%.2f%%); charging half-percent hold",
                device_id,
                state.soc_percent,
            )
            reached_at = timestamp

        extra_s = self._extra_seconds(bounded_power_w, profile)
        elapsed_s = (timestamp - reached_at).total_seconds()
        if elapsed_s >= extra_s or state.soc_percent >= min_soc + 0.5:
            self.reset(device_id)
            logger.info("BEMS min-SOC recovery completed for %s (soc=%.2f%%)", device_id, state.soc_percent)
            return normal_setpoint_w

        return bounded_power_w

    def _blocked(  # noqa: PLR0913 - explicit inputs keep the safety rule readable.
        self,
        *,
        device_id: str,
        sample: BemsPowerSample,
        state: BatteryState,
        normal_setpoint_w: float,
        timestamp: datetime,
        control: BemsControlConfig,
    ) -> bool:
        solar_present = sample.pv_w is not None and sample.pv_w > 0
        if solar_present:
            self._last_solar_seen_at = timestamp
            if self.active.get(device_id):
                logger.info("BEMS min-SOC recovery interrupted by solar power for %s", device_id)
            self.reset(device_id)
            return True
        if not control.min_soc_recovery_enabled:
            self.reset(device_id, forget=True)
            return True
        # Normal BEMS charging (e.g. solar surplus) has priority over recovery.
        if normal_setpoint_w > 0:
            if self.active.get(device_id):
                logger.info("BEMS min-SOC recovery interrupted by normal charge request for %s", device_id)
            self.reset(device_id)
            return True
        return not state.available

    @staticmethod
    def _bounded_power_w(device: BemsDeviceConfig, profile: BatteryProfile, control: BemsControlConfig) -> float:
        """Clamp recovery power to all configured battery/device/global limits."""
        return max(
            0.0,
            min(
                control.min_soc_recovery_power_w,
                profile.max_charge_power_w,
                device.max_output_power_w,
                control.max_output_power_w,
            ),
        )

    def _should_start(self, *, state: BatteryState, trigger_soc: float, timestamp: datetime, control: BemsControlConfig) -> bool:
        if state.soc_percent > trigger_soc:
            return False
        last_solar = self._last_solar_seen_at
        if last_solar is None:
            return True
        return (timestamp - last_solar).total_seconds() >= control.min_soc_recovery_solar_quiet_s

    @staticmethod
    def _extra_seconds(power_w: float, profile: BatteryProfile) -> float:
        """Charge half an SOC percent so integer SOC lands around the middle of the band."""
        effective_power_w = power_w * profile.charge_efficiency
        if effective_power_w <= 0:
            return 0.0
        half_percent_wh = profile.capacity_wh * 0.5 / 100.0
        return half_percent_wh / effective_power_w * 3600.0
