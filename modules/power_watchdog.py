"""Adaptive power watchdog: pause heavy tasks khi Pi5 detect undervoltage.

Poll vcgencmd get_throttled moi N giay. Bit 0 = currently undervoltage.
Khi detected -> pause vision_triggers + log warn -> wait recovery -> resume.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)


def get_throttled() -> int:
    """Doc throttle status tu vcgencmd. Tra 0 neu fail."""
    try:
        out = subprocess.run(
            ["vcgencmd", "get_throttled"],
            capture_output=True, timeout=2, text=True,
        ).stdout.strip()
        return int(out.split("=")[1], 16)
    except Exception as e:
        logger.debug("get_throttled fail: %s", e)
        return 0


class PowerWatchdog:
    """Tu pause heavy tasks khi Pi sut ap."""

    UV_BIT = 0x1            # currently undervoltage
    THROTTLE_BIT = 0x4      # currently throttled

    def __init__(
        self,
        vision_triggers: Optional[dict] = None,
        poll_interval_s: float = 5.0,
        recovery_s: float = 30.0,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        self.vision_triggers = vision_triggers or {}
        self.poll_interval_s = float(poll_interval_s)
        self.recovery_s = float(recovery_s)
        self._stop = stop_event or threading.Event()
        self._paused = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, name="PowerWatchdog", daemon=True,
        )
        self._thread.start()
        logger.info("PowerWatchdog started (poll=%.1fs recovery=%.1fs)",
                    self.poll_interval_s, self.recovery_s)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            t = get_throttled()
            uv = bool(t & self.UV_BIT)
            thr = bool(t & self.THROTTLE_BIT)

            if (uv or thr) and not self._paused:
                logger.warning(
                    "PowerWatchdog: throttled=0x%X (uv=%s thr=%s) -> PAUSING heavy tasks",
                    t, uv, thr,
                )
                self._pause()
                self._paused = True
                self._stop.wait(self.recovery_s)
                continue

            if self._paused and not (uv or thr):
                logger.info("PowerWatchdog: voltage stable -> RESUMING heavy tasks")
                self._resume()
                self._paused = False

            self._stop.wait(self.poll_interval_s)

    def _pause(self) -> None:
        for name, vt in self.vision_triggers.items():
            try:
                if hasattr(vt, "pause"):
                    vt.pause()
                    logger.info("VisionTrigger[%s] paused", name)
            except Exception as e:
                logger.error("Pause vt[%s] fail: %s", name, e)

    def _resume(self) -> None:
        for name, vt in self.vision_triggers.items():
            try:
                if hasattr(vt, "resume"):
                    vt.resume()
                    logger.info("VisionTrigger[%s] resumed", name)
            except Exception as e:
                logger.error("Resume vt[%s] fail: %s", name, e)
