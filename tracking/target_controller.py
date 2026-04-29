"""
Target-centered pan/tilt controller.

The controller receives image-space error and target velocity, then produces
bounded angle setpoints for the pan/tilt mechanism. It keeps PID-like tuning
familiar in the UI, but uses PD + feed-forward with explicit velocity and
acceleration limits so field tuning is less jumpy.
"""
from dataclasses import dataclass
import math
import time
from typing import Optional, Tuple

from core.constants import (
    SERVO_PAN_MIN, SERVO_PAN_MAX, SERVO_TILT_MIN, SERVO_TILT_MAX,
    PID_KP, PID_KD, SERVO_PIX_DEADZONE, ATES_OLU_BOLGE,
)


@dataclass
class ControllerSettings:
    kp: float = PID_KP
    kd: float = PID_KD
    feed_forward: float = 0.18
    deadzone_px: float = float(SERVO_PIX_DEADZONE)
    max_speed_dps: float = 120.0
    max_accel_dps2: float = 360.0
    stale_timeout_s: float = 0.18
    fire_error_px: float = float(ATES_OLU_BOLGE)
    fire_speed_px_s: float = 45.0
    fire_stable_s: float = 0.20
    min_target_age_s: float = 0.12


@dataclass
class ControllerResult:
    pan: float
    tilt: float
    pan_speed: float
    tilt_speed: float
    locked: bool
    fire_ready: bool
    fire_reason: str
    stale: bool
    err_x: float
    err_y: float
    err_speed: float


class TargetController:
    """PD + feed-forward controller with slew limits and lock scoring."""

    def __init__(self, settings: Optional[ControllerSettings] = None):
        self.settings = settings or ControllerSettings()
        self._prev_err_x = 0.0
        self._prev_err_y = 0.0
        self._prev_pan_speed = 0.0
        self._prev_tilt_speed = 0.0
        self._prev_time = time.time()
        self._stable_since: Optional[float] = None

    def reset(self):
        self._prev_err_x = 0.0
        self._prev_err_y = 0.0
        self._prev_pan_speed = 0.0
        self._prev_tilt_speed = 0.0
        self._prev_time = time.time()
        self._stable_since = None

    def update(
        self,
        *,
        delta_x: float,
        delta_y: float,
        target_vx: float,
        target_vy: float,
        frame_w: int,
        frame_h: int,
        current_pan: float,
        current_tilt: float,
        target_age_s: float,
        detection_age_s: float,
        now: Optional[float] = None,
    ) -> ControllerResult:
        now = now or time.time()
        dt = max(now - self._prev_time, 1e-3)
        self._prev_time = now

        s = self.settings
        stale = detection_age_s > s.stale_timeout_s
        eff_dx = 0.0 if abs(delta_x) < s.deadzone_px else delta_x
        eff_dy = 0.0 if abs(delta_y) < s.deadzone_px else delta_y

        norm_x = eff_dx / max(frame_w / 2.0, 1.0)
        norm_y = eff_dy / max(frame_h / 2.0, 1.0)
        derr_x = (norm_x - self._prev_err_x) / dt
        derr_y = (norm_y - self._prev_err_y) / dt
        self._prev_err_x = norm_x
        self._prev_err_y = norm_y

        if stale:
            requested_pan_speed = 0.0
            requested_tilt_speed = 0.0
        else:
            ff_x = (target_vx / max(frame_w / 2.0, 1.0)) * s.feed_forward
            ff_y = (target_vy / max(frame_h / 2.0, 1.0)) * s.feed_forward
            requested_pan_speed = (s.kp * norm_x) + (s.kd * derr_x) + ff_x
            requested_tilt_speed = (s.kp * norm_y) + (s.kd * derr_y) + ff_y

        pan_speed = self._slew(
            requested_pan_speed, self._prev_pan_speed,
            s.max_speed_dps, s.max_accel_dps2, dt)
        tilt_speed = self._slew(
            requested_tilt_speed, self._prev_tilt_speed,
            s.max_speed_dps, s.max_accel_dps2, dt)
        self._prev_pan_speed = pan_speed
        self._prev_tilt_speed = tilt_speed

        pan = self._clamp(current_pan + pan_speed * dt, SERVO_PAN_MIN, SERVO_PAN_MAX)
        tilt = self._clamp(current_tilt + tilt_speed * dt, SERVO_TILT_MIN, SERVO_TILT_MAX)

        err_mag = math.hypot(delta_x, delta_y)
        err_speed = math.hypot(target_vx, target_vy)
        centered = abs(delta_x) <= s.fire_error_px and abs(delta_y) <= s.fire_error_px
        speed_ok = err_speed <= s.fire_speed_px_s
        age_ok = target_age_s >= s.min_target_age_s
        stable = centered and speed_ok and age_ok and not stale

        if stable:
            if self._stable_since is None:
                self._stable_since = now
        else:
            self._stable_since = None

        stable_time = 0.0 if self._stable_since is None else now - self._stable_since
        fire_ready = stable and stable_time >= s.fire_stable_s
        locked = stable or err_mag <= s.fire_error_px * 1.8

        if stale:
            reason = "stale_detection"
        elif not centered:
            reason = "center_error"
        elif not speed_ok:
            reason = "target_moving"
        elif not age_ok:
            reason = "target_age"
        elif not fire_ready:
            reason = "settling"
        else:
            reason = "ready"

        return ControllerResult(
            pan=pan, tilt=tilt,
            pan_speed=pan_speed, tilt_speed=tilt_speed,
            locked=locked, fire_ready=fire_ready, fire_reason=reason,
            stale=stale, err_x=delta_x, err_y=delta_y, err_speed=err_speed)

    @staticmethod
    def _slew(requested: float, previous: float,
              max_speed: float, max_accel: float, dt: float) -> float:
        requested = TargetController._clamp(requested, -max_speed, max_speed)
        max_delta = max_accel * dt
        return TargetController._clamp(requested, previous - max_delta, previous + max_delta)

    @staticmethod
    def _clamp(value: float, lo: float, hi: float) -> float:
        return max(lo, min(hi, value))
