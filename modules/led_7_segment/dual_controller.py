"""DualTM1637Controller - dieu khien 2 module TM1637 doc lap."""

import logging
import time

from modules.led_7_segment.tm1637_display import (
    DEFAULT_BIT_DELAY_US, TM1637Display, _coerce_int, _segment_for_char,
)

logger = logging.getLogger(__name__)


class DualTM1637Controller:
    """Dieu khien 2 module TM1637 doc lap.

    Moi module la 1 instance `TM1637Display` rieng. Neu 1 module fail khoi tao,
    module con lai van hoat dong. Ket qua thao tac tra ve tuple (ok_a, ok_b).

    Dau vao cac method: so nguyen. Dau ra: hien thi tren 1 hoac ca 2 module.
    """

    def __init__(self,
                 clk_a: int, dio_a: int,
                 clk_b: int, dio_b: int,
                 brightness: int = 3,
                 digits_per_module: int = 4,
                 bit_delay_us: float = DEFAULT_BIT_DELAY_US,
                 retry_count: int = 2) -> None:
        pins = {clk_a, dio_a, clk_b, dio_b}
        if len(pins) != 4:
            raise ValueError(
                f"Dual TM1637 requires 4 unique pins, got "
                f"clk_a={clk_a}, dio_a={dio_a}, clk_b={clk_b}, dio_b={dio_b}")

        self.digits_per_module = digits_per_module

        self.display_a = TM1637Display(
            clk_pin=clk_a, dio_pin=dio_a,
            brightness=brightness, num_digits=digits_per_module,
            bit_delay_us=bit_delay_us, retry_count=retry_count)

        self.display_b = TM1637Display(
            clk_pin=clk_b, dio_pin=dio_b,
            brightness=brightness, num_digits=digits_per_module,
            bit_delay_us=bit_delay_us, retry_count=retry_count)

        if not self.display_a.is_available() and not self.display_b.is_available():
            logger.warning(
                "DualTM1637: NEITHER module initialized - running fully stub.")
        elif not self.display_a.is_available():
            logger.warning("DualTM1637: module A unavailable; B only.")
        elif not self.display_b.is_available():
            logger.warning("DualTM1637: module B unavailable; A only.")

    # ----- Per-module shortcuts -----

    def show_on_a(self, n, leading_zeros: bool = False) -> bool:
        return self.display_a.show_number(n, leading_zeros=leading_zeros)

    def show_on_b(self, n, leading_zeros: bool = False) -> bool:
        return self.display_b.show_number(n, leading_zeros=leading_zeros)

    def show_pair(self, n_a, n_b,
                  leading_zeros: bool = False) -> tuple[bool, bool]:
        ok_a = self.display_a.show_number(n_a, leading_zeros=leading_zeros)
        ok_b = self.display_b.show_number(n_b, leading_zeros=leading_zeros)
        return ok_a, ok_b

    def show_wide(self, n, leading_zeros: bool = False) -> tuple[bool, bool]:
        width = self.digits_per_module
        total = width * 2

        n_int = _coerce_int(n)
        if n_int is None:
            ok_a = self.display_a.show_dashes()
            ok_b = self.display_b.show_dashes()
            return ok_a, ok_b

        neg = n_int < 0
        s = str(abs(n_int))
        if len(s) + (1 if neg else 0) > total:
            ok_a = self.display_a.show_dashes()
            ok_b = self.display_b.show_dashes()
            return ok_a, ok_b

        if neg:
            if leading_zeros:
                text = "-" + s.rjust(total - 1, "0")
            else:
                text = ("-" + s).rjust(total, " ")
        else:
            text = s.rjust(total, "0" if leading_zeros else " ")

        segs = [_segment_for_char(c) for c in text]
        ok_a = self.display_a.write_segments(segs[:width])
        ok_b = self.display_b.write_segments(segs[width:])
        return ok_a, ok_b

    def show_time(self, hours, minutes, colon: bool = True,
                  on: str = "a") -> bool:
        target = self.display_a if on == "a" else self.display_b
        return target.show_time(hours, minutes, colon=colon)

    # ----- Global controls -----

    def set_brightness(self, brightness: int) -> tuple[bool, bool]:
        ok_a = self.display_a.set_brightness(brightness)
        ok_b = self.display_b.set_brightness(brightness)
        return ok_a, ok_b

    def clear(self) -> tuple[bool, bool]:
        return self.display_a.clear(), self.display_b.clear()

    def is_fully_available(self) -> bool:
        return self.display_a.is_available() and self.display_b.is_available()

    def cleanup(self) -> None:
        try:
            self.display_a.cleanup()
        except Exception as e:
            logger.debug("DualTM1637: A cleanup error: %s", e)
        try:
            self.display_b.cleanup()
        except Exception as e:
            logger.debug("DualTM1637: B cleanup error: %s", e)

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
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    with DualTM1637Controller(
        clk_a=23, dio_a=24,
        clk_b=16, dio_b=20,
        brightness=3,
    ) as ctrl:
        try:
            ctrl.show_pair(42, 7); time.sleep(2)
            ctrl.show_wide(12345678); time.sleep(2)
            for i in range(0, 100, 5):
                ctrl.show_pair(i, 99 - i)
                time.sleep(0.2)
        except KeyboardInterrupt:
            print("\nInterrupted.")
