"""PWM servo controller - dung gpiozero AngularServo.

Robust implementation:
    - Thread-safe voi RLock + bounded lock timeout.
    - Input validation: NaN/Inf/str/None coerce hoac reject.
    - Retry transient GPIO errors + auto-degrade sau
      max_consecutive_failures.
    - Idempotent cleanup, context manager, __del__ safe.
    - Rate-limit option (min_move_interval_s) bao ve servo khi bi spam.
    - Stub mode khi khong co gpiozero / pin factory.
"""

import logging
import math
import threading
import time
from contextlib import contextmanager
from typing import Optional

from modules.servo_controller.base import BaseServoController

logger = logging.getLogger(__name__)

try:
    from gpiozero import AngularServo
    try:
        from gpiozero.exc import GPIOPinInUse
    except ImportError:
        GPIOPinInUse = Exception
    try:
        from gpiozero.exc import GPIODeviceClosed
    except ImportError:
        GPIODeviceClosed = Exception
    _GPIOZERO_AVAILABLE = True
except ImportError:
    AngularServo = None
    GPIOPinInUse = Exception
    GPIODeviceClosed = Exception
    _GPIOZERO_AVAILABLE = False
    logger.warning(
        "gpiozero is not available. PWMServoController chay stub mode."
    )


MAX_PIN = 255
LOCK_TIMEOUT_S = 1.0
DEFAULT_MAX_FAILURES = 5
MAX_PULSE_WIDTH_S = 0.01  # 10ms safety cap (likely unit error above this)


def _coerce_float(value) -> Optional[float]:
    """Convert sang float. Return None neu None/NaN/Inf/un-parseable."""
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


class PWMServoController(BaseServoController):
    """Servo PWM qua GPIO pin (gpiozero.AngularServo).

    Parameters
    ----------
    name : str
        Ten servo (non-empty).
    pin : int
        BCM GPIO pin (0..255, khong bool).
    min_angle, max_angle : float
        Range goc vat ly. `min < max`.
    min_pulse_width, max_pulse_width : float
        Do rong xung (giay). `0 < min < max <= 10ms`.
    initial_angle : float, optional
        Goc khoi dau - set_angle() duoc goi ngay sau init.
    min_move_interval_s : float
        Khoang thoi gian toi thieu giua 2 lan set_angle (bao ve servo). Default 0.
    retry_count : int
        Retry lan move thanh cong (default 2, tong = retry_count + 1 lan thu).
    max_consecutive_failures : int
        Sau so fail lien tiep nay, auto-degrade ve stub (default 5).

    Notes
    -----
    Public methods (`set_angle`, `cleanup`, `is_available`, ...) KHONG raise.
    Init-time validation (pin, angles, pulse widths, counts) co the raise
    TypeError/ValueError.
    """

    def __init__(
        self,
        name: str,
        pin: int,
        min_angle: float = 0,
        max_angle: float = 180,
        min_pulse_width: float = 0.5e-3,
        max_pulse_width: float = 2.5e-3,
        initial_angle: Optional[float] = None,
        min_move_interval_s: float = 0.0,
        retry_count: int = 2,
        max_consecutive_failures: int = DEFAULT_MAX_FAILURES,
    ) -> None:
        super().__init__(name)

        # ---- Pin ----
        if not isinstance(pin, int) or isinstance(pin, bool):
            raise TypeError(f"pin phai la int (khong bool), got {type(pin).__name__}")
        if pin < 0 or pin > MAX_PIN:
            raise ValueError(f"pin={pin} ngoai range [0, {MAX_PIN}]")

        # ---- Angles ----
        mn = _coerce_float(min_angle)
        mx = _coerce_float(max_angle)
        if mn is None or mx is None:
            raise ValueError(
                f"min_angle/max_angle phai la so: got {min_angle!r}, {max_angle!r}")
        if mn >= mx:
            raise ValueError(f"min_angle ({mn}) phai < max_angle ({mx})")

        # ---- Pulse widths ----
        mnpw = _coerce_float(min_pulse_width)
        mxpw = _coerce_float(max_pulse_width)
        if mnpw is None or mxpw is None:
            raise ValueError(f"pulse widths phai la so")
        if mnpw <= 0 or mxpw <= 0:
            raise ValueError(f"pulse widths phai > 0")
        if mnpw >= mxpw:
            raise ValueError(f"min_pulse_width ({mnpw}) phai < max_pulse_width ({mxpw})")
        if mxpw > MAX_PULSE_WIDTH_S:
            raise ValueError(
                f"max_pulse_width {mxpw}s > {MAX_PULSE_WIDTH_S}s "
                f"(co the ban dang dung don vi sai - phai la giay)")

        # ---- Counts ----
        if not isinstance(retry_count, int) or retry_count < 0:
            raise ValueError(f"retry_count phai la int >= 0, got {retry_count!r}")
        if (not isinstance(max_consecutive_failures, int)
                or max_consecutive_failures < 1):
            raise ValueError(
                f"max_consecutive_failures phai la int >= 1, "
                f"got {max_consecutive_failures!r}")

        # ---- Move interval ----
        mi = _coerce_float(min_move_interval_s)
        if mi is None or mi < 0:
            raise ValueError(
                f"min_move_interval_s phai la so >= 0, got {min_move_interval_s!r}")

        self.pin = pin
        self.min_angle = mn
        self.max_angle = mx
        self.min_pulse_width = mnpw
        self.max_pulse_width = mxpw
        self.retry_count = retry_count
        self._max_fail = max_consecutive_failures
        self._min_move_interval = mi

        self._servo = None
        self._available = False
        self._lock = threading.RLock()
        self._fail_count = 0
        self._last_move_ts = 0.0

        self._try_init_servo()

        # Apply initial angle after GPIO init (so current_angle reflects reality)
        if initial_angle is not None:
            init_a = _coerce_float(initial_angle)
            if init_a is not None:
                self.set_angle(init_a)

    def _try_init_servo(self) -> None:
        if not _GPIOZERO_AVAILABLE:
            logger.warning(
                "PWMServo[%s] stub mode: gpiozero unavailable.", self.name)
            return
        try:
            self._servo = AngularServo(
                self.pin,
                min_angle=self.min_angle,
                max_angle=self.max_angle,
                min_pulse_width=self.min_pulse_width,
                max_pulse_width=self.max_pulse_width,
            )
        except GPIOPinInUse as e:
            logger.error(
                "PWMServo[%s] pin %d in use: %s", self.name, self.pin, e)
            self._servo = None
            return
        except Exception as e:
            logger.warning(
                "PWMServo[%s] stub mode (init failed: %s).", self.name, e)
            self._servo = None
            return

        self._available = True
        logger.info(
            "PWMServo[%s] init on GPIO %d, range [%.1f, %.1f], "
            "pulse [%.3fms, %.3fms]",
            self.name, self.pin,
            self.min_angle, self.max_angle,
            self.min_pulse_width * 1000, self.max_pulse_width * 1000)

    # ----- Helpers -----

    @contextmanager
    def _timed_lock(self):
        got = self._lock.acquire(timeout=LOCK_TIMEOUT_S)
        if not got:
            logger.warning(
                "PWMServo[%s] lock timeout (%.1fs) - op skipped",
                self.name, LOCK_TIMEOUT_S)
            yield False
            return
        try:
            yield True
        finally:
            try:
                self._lock.release()
            except RuntimeError:
                pass

    # ----- Public API -----

    def is_available(self) -> bool:
        return bool(self._available) and not self._closed

    def set_angle_ramp(self, target, step_deg: float = 15.0,
                       step_delay: float = 0.04) -> bool:
        """Ramp servo to target trong nhieu buoc nho de giam peak current.

        Thay vi jump 1 phat (servo full torque -> peak ~600mA SG90),
        chia thanh nhieu buoc step_deg do voi step_delay giay giua moi buoc.

        Tac dung:
        - Peak current giam 30-50% (servo khong can full torque moi buoc)
        - Voltage sag tren rail giam -> Pi 5V on dinh hon
        - Tong thoi gian quay tang ~2-3 lan (vd 90 do: 240ms thay 100ms)

        Tra ve True neu buoc cuoi thanh cong.
        """
        if self._closed:
            return False
        a = _coerce_float(target)
        if a is None:
            logger.warning("PWMServo[%s] ramp invalid target: %r", self.name, target)
            return False
        clamped = max(self.min_angle, min(self.max_angle, a))
        current = self._current_angle if self._current_angle is not None else clamped
        delta = clamped - current
        if abs(delta) <= step_deg:
            return self.set_angle(clamped)
        steps = int(abs(delta) / step_deg)
        direction = 1 if delta > 0 else -1
        angle = current
        for _ in range(steps):
            angle += direction * step_deg
            self.set_angle(angle)
            time.sleep(step_delay)
        # Buoc cuoi cung den dung target
        return self.set_angle(clamped)

    def set_angle(self, angle) -> bool:
        """Quay servo toi goc. Return True neu hardware thuc su apply.

        Stub mode: cap nhat `current_angle` nhung return False (khong drive hardware).
        Input invalid: log warning, return False, khong raise.
        """
        if self._closed:
            logger.debug("PWMServo[%s] set_angle on closed - ignored.", self.name)
            return False

        a = _coerce_float(angle)
        if a is None:
            logger.warning("PWMServo[%s] invalid angle: %r", self.name, angle)
            return False

        clamped = max(self.min_angle, min(self.max_angle, a))

        with self._timed_lock() as got:
            if not got:
                return False

            # Rate limit (toi thieu interval giua 2 lan move)
            if self._min_move_interval > 0:
                elapsed = time.monotonic() - self._last_move_ts
                if 0 < elapsed < self._min_move_interval:
                    time.sleep(self._min_move_interval - elapsed)

            if not self._available:
                # Stub: ghi nhan nhung khong drive
                self._current_angle = clamped
                self._last_move_ts = time.monotonic()
                logger.debug("PWMServo[%s] stub angle=%.1f", self.name, clamped)
                return False

            last_exc = None
            for attempt in range(self.retry_count + 1):
                try:
                    self._servo.angle = clamped
                    self._current_angle = clamped
                    self._last_move_ts = time.monotonic()
                    self._fail_count = 0
                    logger.info("Servo[%s] -> %.1f deg", self.name, clamped)
                    return True
                except GPIODeviceClosed as e:
                    logger.error(
                        "Servo[%s] device closed mid-move: %s", self.name, e)
                    self._available = False
                    return False
                except Exception as e:
                    last_exc = e
                    if attempt < self.retry_count:
                        time.sleep(0.005 * (attempt + 1))
                        continue

            self._fail_count += 1
            logger.warning(
                "Servo[%s] move failed (%d consecutive, attempts=%d): %s",
                self.name, self._fail_count, self.retry_count + 1, last_exc)
            if self._fail_count >= self._max_fail:
                logger.error(
                    "Servo[%s] exceeded %d consecutive failures - "
                    "marking unavailable.", self.name, self._max_fail)
                self._available = False
            return False

    def detach(self) -> bool:
        """Ngung PWM nhung KHONG dong GPIO (servo relax).

        Dung khi muon bot jitter/tieu hao dong dien khi servo idle.
        Co the goi set_angle() lai sau.
        """
        if self._closed or not self._available:
            return False
        with self._timed_lock() as got:
            if not got:
                return False
            try:
                self._servo.detach()
                logger.info("Servo[%s] detached (PWM off).", self.name)
                return True
            except Exception as e:
                logger.debug("Servo[%s] detach failed: %s", self.name, e)
                return False

    def cleanup(self) -> None:
        """Idempotent. Safe tu __del__/signal/finally/2x call."""
        if self._closed:
            return
        self._closed = True

        try:
            with self._timed_lock() as got:
                if got and self._servo is not None:
                    try:
                        self._servo.detach()
                    except Exception as e:
                        logger.debug("Servo[%s] detach at cleanup: %s",
                                     self.name, e)
                    try:
                        self._servo.close()
                    except Exception as e:
                        logger.debug("Servo[%s] close at cleanup: %s",
                                     self.name, e)
        except Exception as e:
            logger.debug("Servo[%s] cleanup lock section: %s", self.name, e)

        self._servo = None
        self._available = False
        logger.info("Servo[%s] cleanup complete.", self.name)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    with PWMServoController(name="demo", pin=18) as servo:
        for angle in (0, 45, 90, 135, 180, 90, 0):
            servo.set_angle(angle)
            time.sleep(1)
