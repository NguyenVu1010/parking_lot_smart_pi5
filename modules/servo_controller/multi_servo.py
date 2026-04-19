"""MultiServoController - dieu khien N servo cung luc, route theo ten.

Dung khi he thong co nhieu servo (vd barrier IN + barrier OUT + servo camera
pan-tilt). Moi servo la 1 instance `BaseServoController` doc lap; neu 1 servo
fail thi cac servo khac van work.
"""

import logging
import threading
from typing import Iterable, Optional

from modules.servo_controller.base import BaseServoController

logger = logging.getLogger(__name__)


class MultiServoController:
    """Manage N named servo controllers. Route command theo ten.

    Parameters
    ----------
    servos : Iterable[BaseServoController], optional
        Danh sach servo khoi tao san. Co the them sau qua `add()`.

    Notes
    -----
    Public methods KHONG raise. Init validation (add non-BaseServoController,
    trung ten) co the raise TypeError/ValueError.
    """

    def __init__(
        self,
        servos: Optional[Iterable[BaseServoController]] = None,
    ) -> None:
        self._servos: dict[str, BaseServoController] = {}
        self._lock = threading.RLock()
        self._closed = False

        if servos:
            for s in servos:
                self.add(s)

    # ----- Registry management -----

    def add(self, servo: BaseServoController) -> None:
        """Them servo moi. Raise ValueError neu ten da ton tai."""
        if self._closed:
            logger.warning("MultiServo: add after close - ignored.")
            return
        if not isinstance(servo, BaseServoController):
            raise TypeError(
                f"servo phai la BaseServoController, got {type(servo).__name__}")
        with self._lock:
            if servo.name in self._servos:
                raise ValueError(
                    f"Servo ten '{servo.name}' da duoc dang ky")
            self._servos[servo.name] = servo
        logger.info("MultiServo: added '%s' (total=%d)",
                    servo.name, len(self._servos))

    def remove(self, name: str) -> bool:
        """Xoa servo theo ten + cleanup no. Return True neu co xoa."""
        with self._lock:
            servo = self._servos.pop(name, None)
        if servo is None:
            logger.debug("MultiServo: remove '%s' - not found", name)
            return False
        try:
            servo.cleanup()
        except Exception as e:
            logger.debug("MultiServo: remove cleanup '%s': %s", name, e)
        logger.info("MultiServo: removed '%s'", name)
        return True

    def get(self, name: str) -> Optional[BaseServoController]:
        """Lay servo theo ten (None neu khong co)."""
        with self._lock:
            return self._servos.get(name)

    def names(self) -> list[str]:
        """Ten tat ca servo dang dang ky."""
        with self._lock:
            return list(self._servos.keys())

    def __len__(self) -> int:
        with self._lock:
            return len(self._servos)

    def __contains__(self, name: str) -> bool:
        with self._lock:
            return name in self._servos

    # ----- Control -----

    def set_angle(self, name: str, angle) -> bool:
        """Quay servo `name` toi `angle`. Return bool.

        Unknown name -> log warning, return False.
        Any exception -> log, return False (tranh 1 servo lau crash nhieu servo).
        """
        if self._closed:
            return False
        servo = self.get(name)
        if servo is None:
            logger.warning("MultiServo: unknown servo '%s'", name)
            return False
        try:
            return bool(servo.set_angle(angle))
        except Exception as e:
            logger.warning("MultiServo: set_angle[%s] exception: %s", name, e)
            return False

    def set_angles(self, mapping: dict) -> dict[str, bool]:
        """Set nhieu servo cung luc: {name -> angle}. Return {name -> bool}."""
        if self._closed or not isinstance(mapping, dict):
            return {}
        results: dict[str, bool] = {}
        for name, angle in mapping.items():
            results[name] = self.set_angle(name, angle)
        return results

    def set_all(self, angle) -> dict[str, bool]:
        """Set TAT CA servo cung 1 goc. Return {name -> bool}."""
        if self._closed:
            return {}
        with self._lock:
            names = list(self._servos.keys())
        return {n: self.set_angle(n, angle) for n in names}

    # ----- State -----

    def all_available(self) -> bool:
        """True neu moi servo deu available."""
        with self._lock:
            servos = list(self._servos.values())
        return all(s.is_available() for s in servos) if servos else False

    def availability(self) -> dict[str, bool]:
        """Map {name -> is_available()}."""
        with self._lock:
            servos = dict(self._servos)
        return {n: s.is_available() for n, s in servos.items()}

    # ----- Lifecycle -----

    def cleanup(self) -> None:
        """Cleanup tat ca servo. Idempotent. Exception 1 cai khong block cai khac."""
        if self._closed:
            return
        self._closed = True
        with self._lock:
            servos = list(self._servos.values())
            self._servos.clear()
        for s in servos:
            try:
                s.cleanup()
            except Exception as e:
                logger.debug(
                    "MultiServo cleanup '%s': %s",
                    getattr(s, "name", "?"), e)
        logger.info("MultiServo: cleanup complete (%d servo).", len(servos))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()
        return False

    def __del__(self):
        try:
            self.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    import time

    from modules.servo_controller.pwm_servo import PWMServoController
    from modules.servo_controller.barrier_servo import BarrierServo

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    with MultiServoController([
        BarrierServo(name="gate_in", pin=18, hold_time=2),
        BarrierServo(name="gate_out", pin=19, hold_time=2),
        PWMServoController(name="cam_pan", pin=20),
    ]) as ctl:
        logger.info("Registered: %s", ctl.names())
        logger.info("Availability: %s", ctl.availability())

        ctl.set_angle("cam_pan", 45)
        ctl.set_angles({"cam_pan": 90})
        time.sleep(1)
        ctl.set_all(30)   # applies to all
