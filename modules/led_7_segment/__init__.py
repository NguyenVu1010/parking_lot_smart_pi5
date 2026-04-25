"""LED 7-segment display module - 74HC595 daisy-chain backend.

Dau vao: so nguyen. Dau ra: dieu khien chuoi 74HC595 qua 3 GPIO
(DATA/CLK/LOAD). Moi digit co 1 chip trong chuoi, static display.
"""

from modules.led_7_segment.base import BaseLEDDisplay
from modules.led_7_segment.hc595_display import HC595Display

__all__ = ["BaseLEDDisplay", "HC595Display"]
