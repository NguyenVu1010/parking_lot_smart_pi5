"""Vision-based gate trigger: open IMMEDIATELY khi detect bien.

Logic don gian: detect plate -> trigger ngay -> cooldown chong spam.
KHONG sustain tracking, KHONG motion-skip (de responsive max).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

import cv2
import numpy as np

logger_top = logging.getLogger(__name__)


def _is_valid_plate(text) -> bool:
    if not text:
        return False
    t = str(text).strip()
    return t not in ("no_plate", "unknown", "") and len(t) >= 4


class VisionTriggerHandler:
    """Continuous plate detector - trigger on first valid detection."""

    def __init__(
        self,
        name: str,
        camera,
        recognizer,
        ir_handler,
        sustain_s: float = 0.5,   # kept for back-compat, NOT used
        sample_fps: float = 2.0,
        cooldown_s: float = 3.0,
        motion_threshold: float = 3.0,  # kept for back-compat, NOT used
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        self.name = name
        self._camera = camera
        self._recognizer = recognizer
        self._ir_handler = ir_handler
        self._sample_period = 1.0 / max(0.5, float(sample_fps))
        self._cooldown_s = float(cooldown_s)
        self._stop = stop_event or threading.Event()
        self._pause_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._logger = logging.getLogger(f"PLsm.VisionTrig[{name}]")

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, name=f"VisionTrig-{self.name}", daemon=True,
        )
        self._thread.start()
        self._logger.info(
            "VisionTrigger started (immediate mode): sample=%.1fFPS cooldown=%.1fs",
            1.0 / self._sample_period, self._cooldown_s,
        )

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=3.0)
        self._thread = None
        self._logger.info("VisionTrigger stopped")

    def pause(self) -> None:
        self._pause_event.set()

    def resume(self) -> None:
        self._pause_event.clear()

    def _run(self) -> None:
        last_trigger = 0.0

        while not self._stop.is_set():
            cycle_start = time.time()

            if self._pause_event.is_set():
                time.sleep(2.0)
                continue

            # Cooldown
            if cycle_start - last_trigger < self._cooldown_s:
                time.sleep(self._sample_period)
                continue

            frame = self._camera.read()
            if frame is None:
                time.sleep(self._sample_period)
                continue

            # Always run OCR (no motion-skip - max responsive)
            plate_text: Optional[str] = None
            try:
                result = self._recognizer.recognize(frame)
                if result and isinstance(result, dict):
                    plate_text = result.get("plate_number")
            except Exception as e:
                self._logger.debug("recognize exception: %s", e)
                plate_text = None

            if _is_valid_plate(plate_text):
                self._logger.info(
                    "Plate %s detected -> trigger NGAY (bypass whitelist)",
                    plate_text,
                )
                try:
                    self._ir_handler.trigger(
                        source="vision_immediate",
                        bypass_whitelist=True,
                    )
                except Exception as e:
                    self._logger.error("trigger failed: %s", e)
                last_trigger = time.time()

            elapsed = time.time() - cycle_start
            sleep_t = self._sample_period - elapsed
            if sleep_t > 0:
                time.sleep(sleep_t)
