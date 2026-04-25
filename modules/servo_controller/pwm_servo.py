"""PWM servo controller - dung gpiozero AngularServo."""

import logging

from modules.servo_controller.base import BaseServoController

logger = logging.getLogger(__name__)

try:
    from gpiozero import AngularServo
except ImportError:
    AngularServo = None
    logger.warning(
        "gpiozero is not available. PWMServoController chay stub mode "
        "(khong dieu khien hardware)."
    )


class PWMServoController(BaseServoController):
    """Servo PWM qua GPIO pin (gpiozero.AngularServo).

    Nhan `name` + `pin`, cung cap `set_angle(angle)` generic.
    Tren non-Pi system: chay stub, ghi log nhung khong drive hardware.

    Parameters
    ----------
    name : str
        Ten servo (vd "barrier_in").
    pin : int
        BCM GPIO pin noi servo signal wire.
    min_angle : int
        Goc nho nhat cho phep (default 0).
    max_angle : int
        Goc lon nhat cho phep (default 180).
    min_pulse_width : float
        Do rong xung toi thieu (giay). Default 0.5 ms.
    max_pulse_width : float
        Do rong xung toi da (giay). Default 2.5 ms.
    """

    def __init__(
        self,
        name: str,
        pin: int,
        min_angle: int = 0,
        max_angle: int = 180,
        min_pulse_width: float = 0.5 / 1000,
        max_pulse_width: float = 2.5 / 1000,
    ) -> None:
        super().__init__(name)
        self.pin = pin
        self.min_angle = min_angle
        self.max_angle = max_angle
        self._servo = None

        if AngularServo is None:
            logger.warning(
                "PWMServoController[%s] stub mode (gpiozero unavailable).",
                self.name)
            return

        try:
            self._servo = AngularServo(
                pin,
                min_angle=min_angle,
                max_angle=max_angle,
                min_pulse_width=min_pulse_width,
                max_pulse_width=max_pulse_width,
            )
        except Exception as e:
            logger.warning(
                "PWMServoController[%s] stub mode (pin factory unavailable: %s).",
                self.name, e,
            )
            self._servo = None
            return

        logger.info(
            "PWMServoController[%s] initialised on GPIO %d (range %d..%d).",
            self.name, pin, min_angle, max_angle,
        )

    def set_angle(self, angle: float) -> None:
        """Quay servo toi `angle` do (clamp vao [min_angle, max_angle])."""
        clamped = max(self.min_angle, min(self.max_angle, float(angle)))
        if self._servo is not None:
            self._servo.angle = clamped
        self._current_angle = clamped
        logger.info("Servo[%s] angle set to %.1f deg.", self.name, clamped)

    def cleanup(self) -> None:
        if self._servo is not None:
            try:
                self._servo.detach()
            except Exception as e:
                logger.debug("Servo[%s] detach failed: %s", self.name, e)
            logger.info("Servo[%s] detached from GPIO %d.", self.name, self.pin)
            self._servo = None


if __name__ == "__main__":
    import time

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    servo = PWMServoController(name="demo", pin=18)
    try:
        for angle in (0, 45, 90, 135, 180, 90, 0):
            servo.set_angle(angle)
            time.sleep(1)
    finally:
        servo.cleanup()
