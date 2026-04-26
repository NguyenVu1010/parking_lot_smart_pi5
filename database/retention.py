"""Auto-retention scheduler: chay dinh ky de xoa du lieu cu.

Chay nhu daemon thread trong ParkTerm. Moi `interval_hours` se kiem tra
va xoa entries trong parking_log.csv + anh trong plates/ cu hon
`keep_days`.

Config (config.yaml):
    retention:
      enabled: true
      keep_days: 30        # giu lai N ngay log + plate images
      interval_hours: 24   # period check (default daily)
"""

from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger(__name__)


class RetentionScheduler:
    """Daemon thread tu xoa du lieu cu.

    Parameters
    ----------
    db : DatabaseManager
    plates_dir : str
        Thu muc anh bien so de cleanup.
    keep_days : int
        Giu lai N ngay du lieu (>= 1).
    interval_hours : float
        Chu ky check (default 24 = daily).
    stop_event : threading.Event
        Su dung de signal stop tu ParkTerm.
    """

    def __init__(
        self,
        db,
        plates_dir: str,
        keep_days: int = 30,
        interval_hours: float = 24.0,
        stop_event: threading.Event | None = None,
    ) -> None:
        if keep_days < 1:
            raise ValueError(f"keep_days phai >= 1, got {keep_days}")
        if interval_hours <= 0:
            raise ValueError(f"interval_hours phai > 0, got {interval_hours}")
        self._db = db
        self._plates_dir = plates_dir
        self._keep_days = int(keep_days)
        self._interval = float(interval_hours) * 3600
        self._stop = stop_event or threading.Event()
        self._thread = None
        self._last_run = None
        self._last_log_removed = 0
        self._last_plates_removed = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, name="RetentionScheduler", daemon=True,
        )
        self._thread.start()
        logger.info(
            "RetentionScheduler started: keep_days=%d interval=%.1fh",
            self._keep_days, self._interval / 3600,
        )

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def stats(self) -> dict:
        with self._lock:
            return {
                "keep_days": self._keep_days,
                "interval_hours": self._interval / 3600,
                "last_run": self._last_run,
                "last_log_removed": self._last_log_removed,
                "last_plates_removed": self._last_plates_removed,
            }

    def run_once(self) -> dict:
        """Chay 1 lan ngay (manual trigger). Return so removed."""
        log_removed = 0
        plates_removed = 0
        try:
            log_removed = self._db.clear_log(older_than_days=self._keep_days)
        except Exception as e:
            logger.exception("RetentionScheduler clear_log fail: %s", e)
        try:
            plates_removed = self._db.clear_plates_dir(
                self._plates_dir, older_than_days=self._keep_days,
            )
        except Exception as e:
            logger.exception("RetentionScheduler clear_plates_dir fail: %s", e)

        from datetime import datetime
        with self._lock:
            self._last_run = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._last_log_removed = log_removed
            self._last_plates_removed = plates_removed

        logger.info(
            "Retention run: log=%d plates=%d (kept=%d days)",
            log_removed, plates_removed, self._keep_days,
        )
        return {
            "log_removed": log_removed,
            "plates_removed": plates_removed,
            "keep_days": self._keep_days,
        }

    def _run(self) -> None:
        # Cho 60s sau khi start de tranh chay ngay luc khoi dong (cho UI ready)
        if self._stop.wait(timeout=60):
            return
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as e:
                logger.exception("RetentionScheduler tick fail: %s", e)
            # Sleep theo interval, nhung wake periodic de check stop
            slept = 0.0
            while slept < self._interval and not self._stop.is_set():
                step = min(30.0, self._interval - slept)
                if self._stop.wait(timeout=step):
                    return
                slept += step
