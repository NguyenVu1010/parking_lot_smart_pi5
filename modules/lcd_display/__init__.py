"""LCD character display module - HD44780 via PCF8574 I2C backpack.

Dau vao: string. Dau ra: hien thi tren LCD character (16x2, 20x4, ...).
"""

from modules.lcd_display.base import BaseLCDDisplay
from modules.lcd_display.i2c_lcd import I2CLCD

__all__ = ["BaseLCDDisplay", "I2CLCD"]
