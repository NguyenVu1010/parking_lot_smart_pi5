"""7-segment encoding helpers - shared giua cac LED driver (HC595, ...).

Bit map theo quy uoc pho bien nhat:
    a=0x01, b=0x02, c=0x04, d=0x08, e=0x10, f=0x20, g=0x40, dp=0x80

         aaa
        f   b
         ggg
        e   c
         ddd  .dp

Cac driver concrete nhan segment byte o format nay va tu xu ly common cathode
vs common anode (invert bit) neu can.
"""

import math
from typing import Optional


# ---------- Segment encodings ----------

SEGMENTS_DIGIT = {
    0: 0x3F, 1: 0x06, 2: 0x5B, 3: 0x4F, 4: 0x66,
    5: 0x6D, 6: 0x7D, 7: 0x07, 8: 0x7F, 9: 0x6F,
}

SEGMENTS_LETTER = {
    'A': 0x77, 'b': 0x7C, 'C': 0x39, 'c': 0x58, 'd': 0x5E,
    'E': 0x79, 'F': 0x71, 'G': 0x3D, 'H': 0x76, 'h': 0x74,
    'I': 0x06, 'J': 0x1E, 'L': 0x38, 'n': 0x54, 'O': 0x3F,
    'o': 0x5C, 'P': 0x73, 'q': 0x67, 'r': 0x50, 'S': 0x6D,
    't': 0x78, 'U': 0x3E, 'u': 0x1C, 'y': 0x6E, 'Z': 0x5B,
}

SEGMENTS_SYMBOL = {
    ' ': 0x00, '-': 0x40, '_': 0x08, '=': 0x48,
    '.': 0x80, '[': 0x39, ']': 0x0F, '?': 0x53,
}

BLANK = 0x00
DASH = 0x40
ERR_PATTERN = [0x79, 0x50, 0x50, 0x00]  # "Err "


# ---------- Helpers (pure - no GPIO) ----------

def _coerce_int(value) -> Optional[int]:
    """Convert value to int safely. Returns None on failure or NaN/Inf."""
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return int(value)
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return None


def _segment_for_char(ch: str) -> int:
    """Return segment byte for 1 character. Unknown char -> BLANK."""
    if not ch:
        return BLANK
    if len(ch) > 1:
        ch = ch[0]
    if ch.isdigit():
        return SEGMENTS_DIGIT[int(ch)]
    if ch in SEGMENTS_SYMBOL:
        return SEGMENTS_SYMBOL[ch]
    if ch in SEGMENTS_LETTER:
        return SEGMENTS_LETTER[ch]
    if ch.lower() in SEGMENTS_LETTER:
        return SEGMENTS_LETTER[ch.lower()]
    if ch.upper() in SEGMENTS_LETTER:
        return SEGMENTS_LETTER[ch.upper()]
    return BLANK


def _encode_number(n: Optional[int], width: int,
                   leading_zeros: bool = False) -> list[int]:
    """Right-align integer into segment bytes. Overflow/None -> all dashes.

    Format:
        42, w=4, lz=False   -> "  42"
        42, w=4, lz=True    -> "0042"
        -15, w=4, lz=False  -> " -15"   (sign immediately before digits)
        -15, w=4, lz=True   -> "-015"   (sign leading, body zero-padded)
    """
    if width <= 0:
        return []
    if n is None:
        return [DASH] * width

    neg = n < 0
    s = str(abs(int(n)))
    total_len = len(s) + (1 if neg else 0)
    if total_len > width:
        return [DASH] * width

    if neg:
        if leading_zeros:
            text = "-" + s.rjust(width - 1, "0")
        else:
            text = ("-" + s).rjust(width, " ")
    else:
        text = s.rjust(width, "0" if leading_zeros else " ")
    return [_segment_for_char(ch) for ch in text]


def _encode_hex(n: Optional[int], width: int,
                uppercase: bool = True,
                leading_zeros: bool = False) -> list[int]:
    """Right-align hex value into segment bytes. Overflow/None -> dashes."""
    if width <= 0:
        return []
    if n is None:
        return [DASH] * width
    neg = n < 0
    hex_str = format(abs(n), "X" if uppercase else "x")
    total_len = len(hex_str) + (1 if neg else 0)
    if total_len > width:
        return [DASH] * width
    if neg:
        if leading_zeros:
            text = "-" + hex_str.rjust(width - 1, "0")
        else:
            text = ("-" + hex_str).rjust(width, " ")
    else:
        text = hex_str.rjust(width, "0" if leading_zeros else " ")
    return [_segment_for_char(c) for c in text]
