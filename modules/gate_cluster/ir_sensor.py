"""IR obstacle sensor (FC-51 va tuong tu) qua GPIO digital input.

FC-51 co 3 chan: VCC (3.3/5V), GND, OUT.
- OUT = LOW khi phat hien vat can trong khoang cach adjustable (default)
- OUT = HIGH khi KHONG co vat can

Dat `invert=True` neu module co logic nguoc (rare).
"""

import logging
from typing import Callable, Optional

logger = logging.getLogger(__name__)

try:
    from gpiozero import DigitalInputDevice
    try:
        from gpiozero.exc import GPIOPinInUse
    except ImportError:
        GPIOPinInUse = Exception
    _GPIOZERO_AVAILABLE = True
except ImportError:
    DigitalInputDevice = None
    GPIOPinInUse = Exception
    _GPIOZERO_AVAILABLE = False
    logger.warning(
        "gpiozero khong co. IRSensor chay stub mode."
    )


MAX_PIN = 255


class IRSensor:
    """Wrapper cho digital IR obstacle sensor.

    Parameters
    ----------
    pin : int
        BCM GPIO pin noi OUT cua sensor.
    invert : bool
        False (default): OUT LOW = triggered (FC-51, pho bien nhat)
        True: OUT HIGH = triggered (hiem)
    bounce_time : float
        Debounce time (giay). Default 0.02 (20ms).
    """

    def __init__(
        self,
        pin: int,
        invert: bool = False,
        bounce_time: float = 0.02,
    ) -> None:
        if isinstance(pin, bool) or not isinstance(pin, int):
            raise TypeError(f"pin phai la int, got {type(pin).__name__}")
        if pin < 0 or pin > MAX_PIN:
            raise ValueError(f"pin={pin} out of range [0, {MAX_PIN}]")
        try:
            bt = float(bounce_time)
            if bt < 0:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError(
                f"bounce_time phai la so >= 0, got {bounce_time!r}")

        self.pin = int(pin)
        self.invert = bool(invert)
        self.bounce_time = bt

        self._device = None
        self._available = False
        self._closed = False

        self._try_init()

    def _try_init(self) -> None:
        if not _GPIOZERO_AVAILABLE:
            logger.warning("IRSensor[pin=%d] stub: gpiozero unavailable.",
                           self.pin)
            return
        try:
            # FC-51 mac dinh active LOW -> pull_up=True, active_state=False
            # Voi invert: active HIGH -> pull_up=False, active_state=True
            pull_up = not self.invert
            self._device = DigitalInputDevice(
                self.pin,
                pull_up=pull_up,
                bounce_time=self.bounce_time,
            )
            self._available = True
            logger.info("IRSensor[pin=%d] init (invert=%s bounce=%.3fs)",
                        self.pin, self.invert, self.bounce_time)
        except GPIOPinInUse as e:
            logger.error("IRSensor[pin=%d] pin in use: %s", self.pin, e)
        except Exception as e:
            logger.error("IRSensor[pin=%d] init failed: %s", self.pin, e)

    def is_available(self) -> bool:
        return bool(self._available) and not self._closed

    def is_triggered(self) -> bool:
        """True neu phat hien vat can. False neu khong / stub mode."""
        if self._closed or not self._available:
            return False
        try:
            return bool(self._device.is_active)
        except Exception as e:
            logger.debug("IRSensor read error: %s", e)
            return False

    def when_triggered(self, callback: Optional[Callable[[], None]]) -> bool:
        """Dang ky callback khi vat can xuat hien (rising transition)."""
        if self._closed or not self._available:
            return False
        try:
            self._device.when_activated = callback
            return True
        except Exception as e:
            logger.warning("IRSensor when_triggered: %s", e)
            return False

    def when_released(self, callback: Optional[Callable[[], None]]) -> bool:
        """Dang ky callback khi vat can bien mat (falling transition)."""
        if self._closed or not self._available:
            return False
        try:
            self._device.when_deactivated = callback
            return True
        except Exception as e:
            logger.warning("IRSensor when_released: %s", e)
            return False

    def cleanup(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._device is not None:
            try:
                self._device.when_activated = None
                self._device.when_deactivated = None
            except Exception:
                pass
            try:
                self._device.close()
            except Exception as e:
                logger.debug("IRSensor close: %s", e)
            self._device = None
        self._available = False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.cleanup()
        return False

    def __del__(self):
        try:
            self.cleanup()
        except Exception:
            pass
