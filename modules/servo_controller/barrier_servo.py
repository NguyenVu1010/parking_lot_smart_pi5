"""BarrierServo - servo chuyen dung cho barrier co auto-close timer."""

import logging
import threading

from modules.servo_controller.pwm_servo import PWMServoController

logger = logging.getLogger(__name__)


class BarrierServo(PWMServoController):
    """Servo dieu khien barrier: open/close + auto-close sau hold_time.

    Ke thua `PWMServoController` (nhan `name` + `pin` + goc), them tinh nang
    specialized cho barrier:
      - `open_angle` / `close_angle`: 2 vi tri co dinh cua barrier
      - `hold_time`: giay giu barrier mo truoc khi tu dong dong
      - `open_barrier()` / `close_barrier()`: shortcut thay vi set_angle()
      - Timer daemon tu dong dong barrier, huy khi goi open/close tiep theo

    Parameters
    ----------
    name : str
        Ten barrier (vd "gate", "entry", "exit"). Default "barrier".
    pin : int
        GPIO pin servo signal. Default 18.
    open_angle : int
        Goc tuong ung vi tri barrier MO. Default 90.
    close_angle : int
        Goc tuong ung vi tri barrier DONG. Default 0.
    hold_time : int
        Giay giu barrier mo truoc khi tu dong dong. Default 5.
    """

    def __init__(
        self,
        name: str = "barrier",
        pin: int = 18,
        open_angle: int = 90,
        close_angle: int = 0,
        hold_time: int = 5,
    ) -> None:
        super().__init__(name=name, pin=pin)
        self.open_angle = open_angle
        self.close_angle = close_angle
        self.hold_time = hold_time
        self._timer: threading.Timer | None = None

    def open_barrier(self) -> None:
        """Quay barrier ve goc mo, bat timer auto-close."""
        self._cancel_timer()
        self.set_angle(self.open_angle)
        logger.info("Barrier[%s] opened (angle=%d).", self.name, self.open_angle)

        self._timer = threading.Timer(self.hold_time, self.close_barrier)
        self._timer.daemon = True
        self._timer.start()
        logger.info("Barrier[%s] auto-close timer started (%ds).",
                    self.name, self.hold_time)

    def close_barrier(self) -> None:
        """Quay barrier ve goc dong, huy timer neu con."""
        self._cancel_timer()
        self.set_angle(self.close_angle)
        logger.info("Barrier[%s] closed (angle=%d).", self.name, self.close_angle)

    def cleanup(self) -> None:
        """Dong barrier ve vi tri an toan roi detach GPIO."""
        self.close_barrier()
        super().cleanup()

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None


if __name__ == "__main__":
    import time

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    barrier = BarrierServo(name="gate")
    try:
        barrier.open_barrier()
        logger.info("Waiting %d seconds for auto-close...", barrier.hold_time)
        time.sleep(barrier.hold_time + 1)
    except KeyboardInterrupt:
        logger.info("Interrupted.")
    finally:
        barrier.cleanup()
