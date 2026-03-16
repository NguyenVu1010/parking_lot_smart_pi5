"""Servo controller module for a parking barrier on Raspberry Pi 5.

Controls a servo motor via PWM using the gpiozero library. Designed to
gracefully degrade on non-Pi systems so that the rest of the application
can still be imported and tested.
"""

import logging
import threading
import time

logger = logging.getLogger(__name__)

try:
    from gpiozero import AngularServo
except ImportError:
    AngularServo = None
    logger.warning(
        "gpiozero is not available. ServoController will not be able to "
        "drive hardware. This is expected on non-Raspberry Pi systems."
    )


class ServoController:
    """Control a servo motor that operates a parking barrier.

    The servo swings between a closed angle and an open angle.  After
    opening, a timer automatically closes the barrier once *hold_time*
    seconds have elapsed.

    Parameters
    ----------
    pin : int
        BCM GPIO pin connected to the servo signal wire (default 18).
    open_angle : int
        Angle in degrees for the barrier-open position (default 90).
    close_angle : int
        Angle in degrees for the barrier-closed position (default 0).
    hold_time : int
        Seconds to keep the barrier open before auto-closing (default 5).
    """

    def __init__(
        self,
        pin: int = 18,
        open_angle: int = 90,
        close_angle: int = 0,
        hold_time: int = 5,
    ) -> None:
        self.pin = pin
        self.open_angle = open_angle
        self.close_angle = close_angle
        self.hold_time = hold_time
        self._timer: threading.Timer | None = None
        self._servo = None

        if AngularServo is None:
            logger.warning(
                "AngularServo unavailable; running in stub mode (no hardware)."
            )
            return

        self._servo = AngularServo(
            pin,
            min_angle=0,
            max_angle=180,
            min_pulse_width=0.5 / 1000,   # 0.5 ms
            max_pulse_width=2.5 / 1000,   # 2.5 ms
        )
        logger.info("ServoController initialised on GPIO pin %d.", pin)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def open_barrier(self) -> None:
        """Rotate the servo to the open position.

        A background timer is started that will automatically close the
        barrier after *hold_time* seconds.  If the barrier is already
        open the timer is reset.
        """
        self._cancel_timer()

        if self._servo is not None:
            self._servo.angle = self.open_angle
        logger.info("Barrier opened (angle=%d).", self.open_angle)

        self._timer = threading.Timer(self.hold_time, self.close_barrier)
        self._timer.daemon = True
        self._timer.start()
        logger.info(
            "Auto-close timer started (%d seconds).", self.hold_time
        )

    def close_barrier(self) -> None:
        """Rotate the servo to the closed position."""
        self._cancel_timer()

        if self._servo is not None:
            self._servo.angle = self.close_angle
        logger.info("Barrier closed (angle=%d).", self.close_angle)

    def cleanup(self) -> None:
        """Close the barrier and release the servo hardware resource."""
        self.close_barrier()

        if self._servo is not None:
            self._servo.detach()
            logger.info("Servo detached from GPIO pin %d.", self.pin)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _cancel_timer(self) -> None:
        """Cancel the auto-close timer if it is running."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    controller = ServoController()
    try:
        controller.open_barrier()
        logger.info(
            "Waiting %d seconds for auto-close...", controller.hold_time
        )
        time.sleep(controller.hold_time + 1)
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    finally:
        controller.cleanup()
