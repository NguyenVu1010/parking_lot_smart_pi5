"""Vision-based gate trigger: open gate when plate detected continuously >=N seconds.

Replace IR sensor for gate trigger. Reads gate camera, runs YOLOv5 plate
detect at sample rate. When plate visible sustained >= sustain_s, calls
existing IRTriggerHandler.trigger() which scans + checks whitelist + opens.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

logger_top = logging.getLogger(__name__)


class VisionTriggerHandler:
    """Continuous plate-presence detector that triggers gate."""

    def __init__(
        self,
        name: str,
        camera,
        recognizer,
        ir_handler,
        sustain_s: float = 0.5,
        sample_fps: float = 3.0,
        cooldown_s: float = 3.0,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        self.name = name
        self._camera = camera
        self._recognizer = recognizer
        self._ir_handler = ir_handler
        self._sustain_s = float(sustain_s)
        self._sample_period = 1.0 / max(0.5, float(sample_fps))
        self._cooldown_s = float(cooldown_s)
        self._stop = stop_event or threading.Event()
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
            "VisionTrigger started: sustain=%.2fs sample=%.1fFPS cooldown=%.1fs",
            self._sustain_s, 1.0 / self._sample_period, self._cooldown_s,
        )

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=3.0)
        self._thread = None
        self._logger.info("VisionTrigger stopped")

    def _run(self) -> None:
        consecutive = 0.0
        last_trigger = 0.0
        while not self._stop.is_set():
            cycle_start = time.time()

            # Cooldown sau lan trigger
            if cycle_start - last_trigger < self._cooldown_s:
                time.sleep(self._sample_period)
                continue

            frame = self._camera.read()
            if frame is None:
                consecutive = 0
                time.sleep(self._sample_period)
                continue

            detected = False
            try:
                # Use plate detector cheap path (no full OCR)
                plate_img = self._recognizer._detect_plate(frame)
                detected = plate_img is not None
            except Exception as e:
                self._logger.debug("detect exception: %s", e)
                detected = False

            if detected:
                consecutive += self._sample_period
                if consecutive >= self._sustain_s:
                    self._logger.info(
                        "Plate sustained %.2fs -> triggering scan+open",
                        consecutive,
                    )
                    try:
                        self._ir_handler.trigger(source="vision")
                    except Exception as e:
                        self._logger.error("trigger failed: %s", e)
                    last_trigger = time.time()
                    consecutive = 0
            else:
                consecutive = 0

            elapsed = time.time() - cycle_start
            sleep_t = self._sample_period - elapsed
            if sleep_t > 0:
                time.sleep(sleep_t)
