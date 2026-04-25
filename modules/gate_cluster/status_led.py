"""StatusLED - cap LED do/xanh hien trang thai cum cong.

    - Do sang  = barrier DONG (closed)
    - Xanh sang = barrier MO (open)
    - Ca 2 sang = canh bao/loi (optional - warning mode)
    - Ca 2 tat = off (cleanup)

Moi LED noi: GPIO --[resistor 220-330R]-- LED --GND (active HIGH).
"""

import logging
import threading

logger = logging.getLogger(__name__)

try:
    from gpiozero import OutputDevice
    try:
        from gpiozero.exc import GPIOPinInUse
    except ImportError:
        GPIOPinInUse = Exception
    _GPIOZERO_AVAILABLE = True
except ImportError:
    OutputDevice = None
    GPIOPinInUse = Exception
    _GPIOZERO_AVAILABLE = False


MAX_PIN = 255


class StatusLED:
    """Cap LED do/xanh hien trang thai cum cong.

    Parameters
    ----------
    red_pin : int
        GPIO pin LED do (closed state).
    green_pin : int
        GPIO pin LED xanh (open state).
    active_high : bool
        True (default): pin HIGH = LED sang
        False: pin LOW = LED sang (common anode circuit, hiem)
    """

    def __init__(
        self,
        red_pin: int,
        green_pin: int,
        active_high: bool = True,
    ) -> None:
        for name, pin in (("red_pin", red_pin), ("green_pin", green_pin)):
            if isinstance(pin, bool) or not isinstance(pin, int):
                raise TypeError(
                    f"{name} phai la int, got {type(pin).__name__}")
            if pin < 0 or pin > MAX_PIN:
                raise ValueError(f"{name}={pin} out of range [0, {MAX_PIN}]")
        if red_pin == green_pin:
            raise ValueError(
                f"red_pin va green_pin phai khac nhau (both={red_pin})")

        self.red_pin = int(red_pin)
        self.green_pin = int(green_pin)
        self.active_high = bool(active_high)

        self._red = None
        self._green = None
        self._available = False
        self._closed = False
        self._lock = threading.Lock()

        self._try_init()

    def _try_init(self) -> None:
        if not _GPIOZERO_AVAILABLE:
            logger.warning(
                "StatusLED[red=%d green=%d] stub: gpiozero unavailable.",
                self.red_pin, self.green_pin)
            return
        try:
            self._red = OutputDevice(
                self.red_pin,
                active_high=self.active_high, initial_value=False)
            self._green = OutputDevice(
                self.green_pin,
                active_high=self.active_high, initial_value=False)
            self._available = True
            logger.info(
                "StatusLED init: red=%d green=%d active_high=%s",
                self.red_pin, self.green_pin, self.active_high)
        except GPIOPinInUse as e:
            logger.error("StatusLED pin in use: %s", e)
            self._safe_close()
        except Exception as e:
            logger.error("StatusLED init failed: %s", e)
            self._safe_close()

    def _safe_close(self) -> None:
        for dev_attr in ("_red", "_green"):
            dev = getattr(self, dev_attr, None)
            if dev is not None:
                try:
                    dev.close()
                except Exception:
                    pass
                setattr(self, dev_attr, None)

    def is_available(self) -> bool:
        return bool(self._available) and not self._closed

    def show_open(self) -> bool:
        """Xanh sang, do tat."""
        if self._closed:
            return False
        with self._lock:
            if not self._available:
                return False
            try:
                self._red.off()
                self._green.on()
                return True
            except Exception as e:
                logger.warning("StatusLED show_open: %s", e)
                return False

    def show_closed(self) -> bool:
        """Do sang, xanh tat."""
        if self._closed:
            return False
        with self._lock:
            if not self._available:
                return False
            try:
                self._green.off()
                self._red.on()
                return True
            except Exception as e:
                logger.warning("StatusLED show_closed: %s", e)
                return False

    def show_warning(self) -> bool:
        """Ca 2 LED sang (loi/canh bao)."""
        if self._closed:
            return False
        with self._lock:
            if not self._available:
                return False
            try:
                self._red.on()
                self._green.on()
                return True
            except Exception as e:
                logger.warning("StatusLED show_warning: %s", e)
                return False

    def off(self) -> bool:
        """Tat ca 2 LED."""
        if self._closed:
            return False
        with self._lock:
            if not self._available:
                return False
            try:
                self._red.off()
                self._green.off()
                return True
            except Exception as e:
                logger.warning("StatusLED off: %s", e)
                return False

    def cleanup(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.off()
        except Exception:
            pass
        self._safe_close()
        self._available = False
        logger.info("StatusLED cleanup complete.")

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
