"""Controller for 2-digit 7-segment LED display via 74HC595 shift register.

Uses 1x 74HC595 for segment data + 2 GPIO pins for digit select.
Software multiplexing alternates between digits at ~100Hz.
"""

import logging
import threading
import time

logger = logging.getLogger(__name__)

try:
    from gpiozero import OutputDevice
except ImportError:
    OutputDevice = None
    logger.warning(
        "gpiozero is not available. "
        "Display functionality will be disabled (non-Pi system)."
    )

# 7-segment encoding cho common cathode (active HIGH)
# Bit order: Q0=a, Q1=b, Q2=c, Q3=d, Q4=e, Q5=f, Q6=g, Q7=dp
#
#     aaa
#    f   b
#     ggg
#    e   c
#     ddd  .dp
#
SEGMENTS = {
    0: 0x3F,  # a,b,c,d,e,f
    1: 0x06,  # b,c
    2: 0x5B,  # a,b,d,e,g
    3: 0x4F,  # a,b,c,d,g
    4: 0x66,  # b,c,f,g
    5: 0x6D,  # a,c,d,f,g
    6: 0x7D,  # a,c,d,e,f,g
    7: 0x07,  # a,b,c
    8: 0x7F,  # a,b,c,d,e,f,g
    9: 0x6F,  # a,b,c,d,f,g
}

BLANK = 0x00


class DisplayController:
    """Control 2-digit 7-segment LED via 74HC595 shift register.

    Attributes:
        data_pin: GPIO pin for 74HC595 DS (serial data).
        clock_pin: GPIO pin for 74HC595 SHCP (shift clock).
        latch_pin: GPIO pin for 74HC595 STCP (storage clock / latch).
        dig1_pin: GPIO pin to select digit 1 (tens).
        dig2_pin: GPIO pin to select digit 2 (ones).
    """

    def __init__(self, data_pin: int = 5, clock_pin: int = 6,
                 latch_pin: int = 13, dig1_pin: int = 19,
                 dig2_pin: int = 26) -> None:
        self._data = None
        self._clock = None
        self._latch = None
        self._dig1 = None
        self._dig2 = None
        self._available = False

        self._digits = [BLANK, BLANK]  # [tens, ones]
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None

        if OutputDevice is not None:
            try:
                self._data = OutputDevice(data_pin)
                self._clock = OutputDevice(clock_pin)
                self._latch = OutputDevice(latch_pin)
                self._dig1 = OutputDevice(dig1_pin)
                self._dig2 = OutputDevice(dig2_pin)
                self._available = True

                self._thread = threading.Thread(
                    target=self._multiplex_loop,
                    name="DisplayMux",
                    daemon=True,
                )
                self._thread.start()

                logger.info(
                    "74HC595 display initialized: DS=%d, SHCP=%d, STCP=%d, "
                    "DIG1=%d, DIG2=%d",
                    data_pin, clock_pin, latch_pin, dig1_pin, dig2_pin,
                )
            except Exception as e:
                logger.warning("Failed to initialize 74HC595 display: %s", e)
                self._available = False
        else:
            logger.warning("Display not initialized (gpiozero unavailable).")

    def _shift_out(self, data: int) -> None:
        """Shift 8 bits out to 74HC595 (MSB first), then latch."""
        for i in range(7, -1, -1):
            if data & (1 << i):
                self._data.on()
            else:
                self._data.off()
            self._clock.on()
            self._clock.off()
        self._latch.on()
        self._latch.off()

    def _multiplex_loop(self) -> None:
        """Continuously alternate between 2 digits (~100Hz per digit)."""
        while not self._stop_event.is_set():
            with self._lock:
                d = list(self._digits)

            # Digit 1 (tens): tat digit 2 truoc, shift data, bat digit 1
            self._dig2.off()
            self._shift_out(d[0])
            self._dig1.on()
            time.sleep(0.005)

            # Digit 2 (ones): tat digit 1 truoc, shift data, bat digit 2
            self._dig1.off()
            self._shift_out(d[1])
            self._dig2.on()
            time.sleep(0.005)

    def show_number(self, n: int) -> None:
        """Display a number (0-99) on the 2-digit LED.

        Args:
            n: The number to display, clamped to the range 0-99.
        """
        n = max(0, min(99, n))
        tens = n // 10
        ones = n % 10

        with self._lock:
            self._digits[0] = SEGMENTS[tens] if tens > 0 else BLANK
            self._digits[1] = SEGMENTS[ones]

        if not self._available:
            logger.debug("Display unavailable; would show: %d", n)
            return

        logger.debug("Displaying number: %d", n)

    def clear(self) -> None:
        """Clear all segments on the display."""
        with self._lock:
            self._digits = [BLANK, BLANK]

        if self._available:
            self._dig1.off()
            self._dig2.off()
            self._shift_out(BLANK)

        logger.info("Display cleared.")

    def cleanup(self) -> None:
        """Clean shutdown: stop multiplex thread, clear display, close GPIO."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)
        self.clear()

        for dev in (self._data, self._clock, self._latch,
                    self._dig1, self._dig2):
            if dev:
                dev.close()

        logger.info("Display cleanup complete.")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    display = DisplayController()

    try:
        for i in range(13):
            print(f"Showing: {i}")
            display.show_number(i)
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        display.cleanup()
