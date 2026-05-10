"""Vision-based gate trigger: open when SAME plate text detected continuously >= sustain_s.

Replace IR sensor for gate trigger. Reads gate camera, runs FULL YOLOv5 detect+OCR
at sample rate. Tracks plate text across frames. When SAME plate text persists for
>= sustain_s consecutive samples, calls IRTriggerHandler.trigger(bypass_whitelist=True).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

logger_top = logging.getLogger(__name__)


def _is_valid_plate(text) -> bool:
    if not text:
        return False
    t = str(text).strip()
    return t not in ("no_plate", "unknown", "") and len(t) >= 4


class VisionTriggerHandler:
    """Continuous same-plate sustain detector that triggers gate."""

    def __init__(
        self,
        name: str,
        camera,
        recognizer,
        ir_handler,
        sustain_s: float = 1.0,
        sample_fps: float = 2.0,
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
            "VisionTrigger started (same-plate-sustain): sustain=%.2fs sample=%.1fFPS cooldown=%.1fs",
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
        last_plate: Optional[str] = None
        first_seen_time = 0.0
        last_trigger = 0.0

        while not self._stop.is_set():
            cycle_start = time.time()

            # Cooldown sau lan trigger
            if cycle_start - last_trigger < self._cooldown_s:
                time.sleep(self._sample_period)
                continue

            frame = self._camera.read()
            if frame is None:
                last_plate = None
                first_seen_time = 0.0
                time.sleep(self._sample_period)
                continue

            # Full OCR per frame (~200ms tren Pi5)
            plate_text: Optional[str] = None
            try:
                result = self._recognizer.recognize(frame)
                if result and isinstance(result, dict):
                    plate_text = result.get("plate_number")
            except Exception as e:
                self._logger.debug("recognize exception: %s", e)
                plate_text = None

            if _is_valid_plate(plate_text):
                if plate_text == last_plate:
                    # Same plate continuing - check if sustained
                    duration = cycle_start - first_seen_time
                    if duration >= self._sustain_s:
                        self._logger.info(
                            "Plate '%s' sustained %.2fs -> trigger (bypass whitelist)",
                            plate_text, duration,
                        )
                        try:
                            self._ir_handler.trigger(
                                source=f"vision_sustained_{duration:.1f}s",
                                bypass_whitelist=True,
                            )
                        except Exception as e:
                            self._logger.error("trigger failed: %s", e)
                        last_trigger = time.time()
                        last_plate = None
                        first_seen_time = 0.0
                else:
                    # New / different plate - reset tracking
                    self._logger.debug("Plate seen: %s", plate_text)
                    last_plate = plate_text
                    first_seen_time = cycle_start
            else:
                # No valid plate this frame - reset
                last_plate = None
                first_seen_time = 0.0

            elapsed = time.time() - cycle_start
            sleep_t = self._sample_period - elapsed
            if sleep_t > 0:
                time.sleep(sleep_t)
