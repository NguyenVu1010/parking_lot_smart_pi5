"""GateCluster - cum cong gom servo + IR sensor + 2 LED.

Compose:
    - BarrierServo (tu modules.servo_controller) cho co che mo/dong
    - IRSensor cho phat hien vat can/xe
    - StatusLED cho hien trang thai (do=dong, xanh=mo)

Moi instance = 1 cum cong doc lap. Co the tao N instance cho N cum cong
voi pin khac nhau. Subclass de custom hanh vi (vd tu dong mo khi IR trigger).
"""

import logging
import threading
from typing import Callable, Optional

from modules.gate_cluster.base import (
    BaseGateCluster, STATE_OPEN, STATE_CLOSED,
)
from modules.gate_cluster.ir_sensor import IRSensor
from modules.gate_cluster.status_led import StatusLED
from modules.servo_controller import BarrierServo

logger = logging.getLogger(__name__)


class _NullIR:
    """Stub IR sensor — never triggers (khi ir_pin=null trong config)."""
    def __init__(self): self._available = False
    def when_triggered(self, cb): pass
    def is_triggered(self): return False
    def is_obstacle(self): return False
    def is_available(self): return False
    def cleanup(self): pass
    def close(self): pass


class _NullLED:
    """Stub status LED — no-op (khi red/green_led_pin=null)."""
    def show_closed(self): pass
    def show_open(self): pass
    def show_warning(self): pass
    def all_off(self): pass
    def off(self): pass
    def cleanup(self): pass
    def close(self): pass


class GateCluster(BaseGateCluster):
    """Cum cong hoan chinh: servo + IR + 2 LED.

    Parameters
    ----------
    name : str
        Dinh danh cum cong (vd "gate_in", "gate_out").
    servo_pin : int
        GPIO pin servo barrier.
    ir_pin : int
        GPIO pin IR sensor OUT.
    red_led_pin : int
        GPIO pin LED do (closed indicator).
    green_led_pin : int
        GPIO pin LED xanh (open indicator).
    open_angle : int
        Goc servo khi mo. Default 90.
    close_angle : int
        Goc servo khi dong. Default 0.
    hold_time : int
        Giay giu mo truoc khi tu dong dong. 0 = khong auto-close. Default 5.
    ir_invert : bool
        True neu IR sensor logic nguoc. Default False (FC-51 chuan).
    ir_bounce_time : float
        Debounce time IR. Default 0.02s.
    safety_hold_on_obstacle : bool
        True (default): `close()` bi chan neu IR dang trigger (tranh ket xe).
        Dung False neu khong muon safety check (vd cong ra).

    Notes
    -----
    Init validation co the raise TypeError/ValueError.
    Public method (open/close/toggle/is_obstacle/cleanup) KHONG raise.

    Thread-safe: state transitions duoc bao ve boi RLock.
    Idempotent cleanup + context manager + __del__.
    Subclass co the override open/close de custom behavior
    (vd them sound, log, rate limit, ...).
    """

    def __init__(
        self,
        name: str,
        servo_pin: int,
        ir_pin: int,
        red_led_pin: int,
        green_led_pin: int,
        open_angle: int = 90,
        close_angle: int = 0,
        hold_time: int = 5,
        ir_invert: bool = False,
        ir_bounce_time: float = 0.02,
        safety_hold_on_obstacle: bool = True,
    ) -> None:
        super().__init__(name)

        # Validate pins unique (chi check active pins, bo qua None/0)
        active = [p for p in (servo_pin, ir_pin, red_led_pin, green_led_pin) if p]
        if len(active) != len(set(active)):
            raise ValueError(
                f"GateCluster[{name}] active pins phai khac nhau: "
                f"servo={servo_pin} ir={ir_pin} "
                f"red={red_led_pin} green={green_led_pin}")

        self.servo_pin = servo_pin
        self.ir_pin = ir_pin
        self.red_led_pin = red_led_pin
        self.green_led_pin = green_led_pin
        self.open_angle = open_angle
        self.close_angle = close_angle
        self.hold_time = hold_time
        self.safety_hold_on_obstacle = bool(safety_hold_on_obstacle)

        self._lock = threading.RLock()
        self._timer_lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._obstacle_callbacks: list[Callable[[], None]] = []

        # Components - init in order, with safe rollback on failure
        self._servo = None
        self._ir = None
        self._led = None

        try:
            # Auto-extend servo range neu open/close vuot ngoai default [0, 180]
            servo_min = min(0, open_angle, close_angle)
            servo_max = max(180, open_angle, close_angle)
            self._servo = BarrierServo(
                name=name, pin=servo_pin,
                open_angle=open_angle, close_angle=close_angle,
                hold_time=0,   # Disable BarrierServo's timer; we manage our own
                min_angle=servo_min,
                max_angle=servo_max,
            )
            if ir_pin:
                self._ir = IRSensor(
                    pin=ir_pin, invert=ir_invert,
                    bounce_time=ir_bounce_time,
                )
            else:
                self._ir = _NullIR()
                logger.info("GateCluster[%s]: IR sensor DISABLED (pin=null)", name)
            if red_led_pin and green_led_pin:
                self._led = StatusLED(
                    red_pin=red_led_pin, green_pin=green_led_pin,
                )
            else:
                self._led = _NullLED()
                logger.info("GateCluster[%s]: status LED DISABLED", name)
        except Exception as e:
            logger.error("GateCluster[%s] init failed: %s - roll back", name, e)
            self._safe_cleanup_components()
            raise

        # Subscribe IR obstacle dispatch
        self._ir.when_triggered(self._on_ir_triggered)

        # Initial state: closed
        try:
            self._servo.set_angle_ramp(close_angle)
            self._schedule_detach()
        except Exception as e:
            logger.debug("GateCluster[%s] initial servo: %s", name, e)
        self._led.show_closed()
        self._state = STATE_CLOSED
        logger.info(
            "GateCluster[%s] init: servo=%d ir=%s red=%s green=%s hold=%ds",
            name, servo_pin,
            ir_pin or "OFF", red_led_pin or "OFF", green_led_pin or "OFF",
            hold_time)

    def _safe_cleanup_components(self) -> None:
        """Cleanup tung component, nuot exception."""
        for comp in (self._led, self._ir, self._servo):
            if comp is not None:
                try:
                    comp.cleanup()
                except Exception:
                    pass
        self._servo = None
        self._ir = None
        self._led = None

    # ----- Timer management -----

    def _cancel_timer_unlocked(self) -> None:
        if self._timer is not None:
            try:
                self._timer.cancel()
            except Exception:
                pass
            self._timer = None

    def _start_auto_close_timer(self) -> None:
        """Caller giu _timer_lock."""
        if self.hold_time <= 0 or self._closed_flag:
            return
        t = threading.Timer(self.hold_time, self._auto_close)
        t.daemon = True
        t.start()
        self._timer = t

    def _auto_close(self) -> None:
        """Goi tu Timer thread khi het hold_time."""
        if self._closed_flag:
            return
        logger.info("GateCluster[%s] auto-close timer fired", self.name)
        self.close()

    # ----- Public API -----

    def _schedule_detach(self, delay_s: float = 0.7) -> None:
        """Sau delay_s giay, tat PWM (detach) de tranh jitter khi software PWM.

        Servo duoc giu o vi tri boi co khi (gear) cua chinh no.
        Re-attach tu dong khi set_angle() lan sau.
        """
        def _do_detach():
            try:
                self._servo.detach()
            except Exception:
                pass
        threading.Timer(delay_s, _do_detach).start()

    def open(self) -> bool:
        """Mo barrier + bat LED xanh + start auto-close timer."""
        if self._closed_flag:
            logger.debug("GateCluster[%s] open on closed - ignored", self.name)
            return False
        with self._lock:
            if self._closed_flag:
                return False
            with self._timer_lock:
                self._cancel_timer_unlocked()
            try:
                self._servo.set_angle_ramp(self.open_angle)
                self._schedule_detach()
            except Exception as e:
                logger.warning("GateCluster[%s] servo open failed: %s",
                               self.name, e)
            self._led.show_open()
            self._state = STATE_OPEN
            logger.info("GateCluster[%s] OPENED", self.name)
            with self._timer_lock:
                self._start_auto_close_timer()
            return True

    def close(self) -> bool:
        """Dong barrier + bat LED do + cancel timer.

        Neu `safety_hold_on_obstacle=True` va IR dang trigger, KHONG dong.
        Tra False va log warning.
        """
        if self._closed_flag:
            return False
        with self._lock:
            if self._closed_flag:
                return False
            if self.safety_hold_on_obstacle and self.is_obstacle():
                logger.warning(
                    "GateCluster[%s] close blocked: IR sensor phat hien "
                    "vat can. Khong dong de tranh ket xe.", self.name)
                # Keep LEDs/state as-is. Schedule retry sau 1 giay
                with self._timer_lock:
                    self._cancel_timer_unlocked()
                    if not self._closed_flag:
                        t = threading.Timer(1.0, self._retry_close)
                        t.daemon = True
                        t.start()
                        self._timer = t
                return False

            with self._timer_lock:
                self._cancel_timer_unlocked()
            try:
                self._servo.set_angle_ramp(self.close_angle)
                self._schedule_detach()
            except Exception as e:
                logger.warning("GateCluster[%s] servo close failed: %s",
                               self.name, e)
            self._led.show_closed()
            self._state = STATE_CLOSED
            logger.info("GateCluster[%s] CLOSED", self.name)
            return True

    def _retry_close(self) -> None:
        """Thu close lai sau khi IR da released (goi tu Timer)."""
        if self._closed_flag or self._state == STATE_CLOSED:
            return
        self.close()

    def is_obstacle(self) -> bool:
        """True neu IR sensor dang phat hien vat can."""
        if self._closed_flag:
            return False
        return self._ir.is_triggered()

    def on_obstacle(self, callback: Callable[[], None]) -> bool:
        """Dang ky callback goi khi IR trigger (co vat can xuat hien).

        Ho tro nhieu callback - dispatch tat ca khi IR trigger.
        Return True luon (stored in-memory, khong can hardware).
        """
        if self._closed_flag:
            return False
        if not callable(callback):
            logger.warning("GateCluster[%s] on_obstacle: callback not callable",
                           self.name)
            return False
        self._obstacle_callbacks.append(callback)
        return True

    def _on_ir_triggered(self) -> None:
        """Goi tu gpiozero callback thread khi IR trigger."""
        if self._closed_flag:
            return
        logger.debug("GateCluster[%s] IR triggered", self.name)
        # Fan out to user callbacks
        for cb in list(self._obstacle_callbacks):
            try:
                cb()
            except Exception as e:
                logger.warning("GateCluster[%s] obstacle callback error: %s",
                               self.name, e)

    def cleanup(self) -> None:
        """Idempotent. Cancel timer + close servo + IR + LED."""
        if self._closed_flag:
            return
        self._closed_flag = True

        # Stop timer first so it khong fire after cleanup
        with self._timer_lock:
            t = self._timer
            self._cancel_timer_unlocked()
        if t is not None and t.is_alive():
            try:
                t.join(timeout=1.0)
            except Exception:
                pass

        # Clear callbacks
        self._obstacle_callbacks.clear()

        # Close components in safe order: LEDs off, servo to safe pos, IR
        if self._led is not None:
            try:
                self._led.off()
                self._led.cleanup()
            except Exception as e:
                logger.debug("GateCluster[%s] LED cleanup: %s", self.name, e)
        if self._servo is not None:
            try:
                self._servo.cleanup()
            except Exception as e:
                logger.debug("GateCluster[%s] servo cleanup: %s", self.name, e)
        if self._ir is not None:
            try:
                self._ir.cleanup()
            except Exception as e:
                logger.debug("GateCluster[%s] IR cleanup: %s", self.name, e)

        logger.info("GateCluster[%s] cleanup complete.", self.name)


if __name__ == "__main__":
    import time

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    with GateCluster(
        name="demo_gate",
        servo_pin=18, ir_pin=17, red_led_pin=22, green_led_pin=23,
        hold_time=3,
    ) as gate:
        gate.open()
        logger.info("Waiting auto-close (3s)...")
        time.sleep(4)
        gate.open()
        time.sleep(1)
        gate.close()
