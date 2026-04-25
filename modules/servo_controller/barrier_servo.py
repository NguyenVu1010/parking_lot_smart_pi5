"""BarrierServo - servo chuyen dung cho barrier co auto-close timer.

Ke thua `PWMServoController`. Xu ly timer race conditions:
    - Open khi dang mo -> reset timer (khong chay 2 timer).
    - Close thu cong khi timer dang cho -> cancel timer.
    - Cleanup khi timer dang cho -> cancel + join.
    - Timer fire sau cleanup -> no-op (check _closed).
"""

import logging
import threading
from typing import Optional

from modules.servo_controller.pwm_servo import PWMServoController, _coerce_float

logger = logging.getLogger(__name__)


class BarrierServo(PWMServoController):
    """Servo dieu khien barrier: open/close + auto-close sau hold_time.

    Parameters
    ----------
    name : str
        Ten barrier (vd "gate", "entry", "exit"). Default "barrier".
    pin : int
        GPIO pin servo signal (BCM). Default 18 (chan vat ly 12).
    open_angle : int
        Goc tuong ung vi tri barrier MO. Default 90. Ho tro goc am (vd -90).
    close_angle : int
        Goc tuong ung vi tri barrier DONG. Default 0.
    hold_time : int
        Giay giu barrier mo truoc khi tu dong dong. Default 5.
    min_angle, max_angle : int | None
        Range cho phep cua servo. Neu None (default), tu dong mo rong de
        bao gom open_angle va close_angle - tranh bi clamp khi dung goc am.
    """

    def __init__(
        self,
        name: str = "barrier",
        pin: int = 18,
        open_angle: int = 90,
        close_angle: int = 0,
        hold_time: int = 5,
        min_angle: int | None = None,
        max_angle: int | None = None,
    ) -> None:
        if min_angle is None:
            min_angle = min(0, open_angle, close_angle)
        if max_angle is None:
            max_angle = max(180, open_angle, close_angle)
        super().__init__(
            name=name, pin=pin,
            min_angle=min_angle, max_angle=max_angle,
        )
        self.open_angle = open_angle
        self.close_angle = close_angle
        self.hold_time = hold_time
        self._timer: threading.Timer | None = None

        super().__init__(name=name, pin=pin, **kwargs)

        # Coerce + clamp open/close vao range servo
        oa = _coerce_float(open_angle)
        ca = _coerce_float(close_angle)
        if oa is None or ca is None:
            raise ValueError(
                f"open_angle/close_angle phai la so: "
                f"got {open_angle!r}, {close_angle!r}")

        if oa == ca:
            raise ValueError(
                f"open_angle ({oa}) phai khac close_angle ({ca})")

        oa_clamped = max(self.min_angle, min(self.max_angle, oa))
        ca_clamped = max(self.min_angle, min(self.max_angle, ca))
        if oa_clamped != oa:
            logger.warning(
                "Barrier[%s] open_angle %.1f clamp ve %.1f",
                self.name, oa, oa_clamped)
        if ca_clamped != ca:
            logger.warning(
                "Barrier[%s] close_angle %.1f clamp ve %.1f",
                self.name, ca, ca_clamped)

        self.open_angle = oa_clamped
        self.close_angle = ca_clamped
        self.hold_time = ht

        self._timer_lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._is_open = False

    # ----- Public API -----

    def open_barrier(self) -> bool:
        """Mo barrier + start auto-close timer. Return True neu set_angle ok."""
        if self._closed:
            logger.debug("Barrier[%s] open on closed - ignored.", self.name)
            return False

        with self._timer_lock:
            self._cancel_timer_unlocked()
            # Neu cleanup xen vao giua -> abort
            if self._closed:
                return False
            ok = self.set_angle(self.open_angle)
            self._is_open = True
            logger.info(
                "Barrier[%s] opened (angle=%.1f)", self.name, self.open_angle)

            if self.hold_time > 0 and not self._closed:
                t = threading.Timer(self.hold_time, self._auto_close)
                t.daemon = True
                t.start()
                self._timer = t
                logger.info(
                    "Barrier[%s] auto-close timer armed (%.1fs)",
                    self.name, self.hold_time)
            return ok

    def close_barrier(self) -> bool:
        """Dong barrier manual + cancel auto-close timer."""
        if self._closed:
            logger.debug("Barrier[%s] close on closed - ignored.", self.name)
            return False

        with self._timer_lock:
            self._cancel_timer_unlocked()
            if self._closed:
                return False
            ok = self.set_angle(self.close_angle)
            self._is_open = False
            logger.info(
                "Barrier[%s] closed (angle=%.1f)", self.name, self.close_angle)
            return ok

    def _auto_close(self) -> None:
        """Called tu threading.Timer khi hold_time expire."""
        # Early exit neu cleanup da chay - tranh cham hardware da close
        if self._closed:
            return
        with self._timer_lock:
            if self._closed:
                return  # race voi cleanup - bo qua
            self.set_angle(self.close_angle)
            self._is_open = False
            self._timer = None
            logger.info("Barrier[%s] auto-closed.", self.name)

    def _cancel_timer_unlocked(self) -> None:
        """Huy timer hien tai. Caller phai dang giu `_timer_lock`."""
        t = self._timer
        if t is not None:
            try:
                t.cancel()
            except Exception as e:
                logger.debug("Barrier[%s] timer cancel: %s", self.name, e)
            self._timer = None

    @property
    def is_open(self) -> bool:
        return self._is_open

    def cleanup(self) -> None:
        """Idempotent. Cancel timer + wait join + dong barrier ve safe position."""
        if self._closed:
            return

        # Lay reference timer + set closed truoc khi set_angle de _auto_close
        # (neu dang chay) biet phai bo qua
        with self._timer_lock:
            t = self._timer
            self._cancel_timer_unlocked()

        if t is not None and t.is_alive():
            try:
                t.join(timeout=1.0)
            except Exception as e:
                logger.debug("Barrier[%s] timer join: %s", self.name, e)

        # Dong barrier ve close_angle truoc khi detach GPIO (an toan)
        try:
            with self._timer_lock:
                self.set_angle(self.close_angle)
                self._is_open = False
        except Exception as e:
            logger.debug("Barrier[%s] cleanup close: %s", self.name, e)

        super().cleanup()


if __name__ == "__main__":
    import time

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    with BarrierServo(name="gate", hold_time=2) as barrier:
        try:
            barrier.open_barrier()
            logger.info("Waiting for auto-close...")
            time.sleep(barrier.hold_time + 1)

            barrier.open_barrier()
            time.sleep(0.5)
            barrier.close_barrier()   # manual close - cancels timer
        except KeyboardInterrupt:
            logger.info("Interrupted.")
