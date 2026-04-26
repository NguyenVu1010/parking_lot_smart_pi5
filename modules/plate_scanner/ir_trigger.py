"""IRTriggerHandler: glue logic IRSensor -> scan plate -> open barrier.

Flow khi IR sensor activated (xe vao tam ngam):
    1. Check cooldown -> bo qua neu vua trigger
    2. scanner.scan_now() -> ScanResult
    3. Khong detect plate -> log + bo qua (khong mo)
    4. Mode "all" -> mo barrier
    5. Mode "whitelist" -> kiem tra db.is_whitelisted -> mo neu OK
    6. Log entry vao DB (qua scanner)
    7. Trigger optional notify_callback (vd cho web UI realtime)

Dung:
    handler = IRTriggerHandler(scanner, barrier, db, mode="whitelist", action="IN")
    ir_sensor.when_triggered(handler)   # IR active -> handler() goi
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class IRTriggerHandler:
    """Callback class wrapping logic IR -> scan -> barrier.

    Parameters
    ----------
    scanner : OnDemandPlateScanner
        Scanner de chup + OCR.
    barrier : BarrierServo | None
        Servo dieu khien barrier. Neu None, chi log khong mo.
    db : DatabaseManager | None
        DB de check whitelist + log_entry. Neu None, skip whitelist.
    mode : str
        "all" -> mo cho moi xe co plate detect duoc.
        "whitelist" -> chi mo neu plate co trong vehicles.csv.
    action : str
        "IN" hoac "OUT" - dung khi log_entry.
    cooldown : float
        So giay min giua 2 trigger lien tiep (debounce mem). Default 3.0s.
    notify_callback : callable(dict) | None
        Goi sau khi xu ly xong, tham so la dict {plate, allowed, opened, ...}.
        Cho web UI hien thi realtime hoac log custom.
    """

    def __init__(
        self,
        scanner,
        barrier=None,
        db=None,
        mode: str = "all",
        action: str = "IN",
        cooldown: float = 3.0,
        notify_callback: Optional[Callable[[dict], None]] = None,
    ) -> None:
        if scanner is None:
            raise ValueError("IRTriggerHandler: scanner khong duoc None")
        if mode not in ("all", "whitelist"):
            raise ValueError(f"IRTriggerHandler: mode invalid '{mode}'")
        if action not in ("IN", "OUT"):
            raise ValueError(f"IRTriggerHandler: action invalid '{action}'")

        self._scanner = scanner
        self._barrier = barrier
        self._db = db
        self._mode = mode
        self._action = action
        self._cooldown = max(0.0, float(cooldown))
        self._notify = notify_callback

        self._last_trigger = 0.0
        self._lock = threading.Lock()
        self._stats = {"triggers": 0, "scans_ok": 0, "opened": 0, "denied": 0, "no_plate": 0}

    @property
    def stats(self) -> dict:
        with self._lock:
            return dict(self._stats)

    def __call__(self) -> Optional[dict]:
        """Goi tu IR callback. Return summary dict de caller co the inspect."""
        return self.trigger()

    def trigger(self, source: str = "ir_sensor") -> Optional[dict]:
        """Xu ly 1 trigger event. Return summary dict.

        Args:
            source: nguon trigger (vd "ir_sensor", "manual_web", "test")

        Returns:
            Dict: {plate, confidence, allowed, opened, error, source} hoac None
            neu bi cooldown skip.
        """
        now = time.time()
        with self._lock:
            elapsed = now - self._last_trigger
            if elapsed < self._cooldown:
                logger.debug(
                    "Trigger skip: cooldown %.2fs < %.2fs (source=%s)",
                    elapsed, self._cooldown, source,
                )
                return None
            self._last_trigger = now
            self._stats["triggers"] += 1

        logger.info("Trigger received from %s (mode=%s action=%s)",
                    source, self._mode, self._action)

        # Scan via scanner. KHONG log_to_db ngay - se log sau khi check whitelist
        result = self._scanner.scan_now(action=self._action, log_to_db=False)
        summary = {
            "source": source,
            "action": self._action,
            "plate": result.plate_number,
            "confidence": result.confidence,
            "allowed": False,
            "opened": False,
            "logged": False,
            "error": result.error,
            "frame_b64": result.frame_b64,
            "plate_b64": result.plate_b64,
        }

        if not result.plate_number:
            with self._lock:
                self._stats["no_plate"] += 1
            logger.info("Trigger: no_plate detected (error=%s)", result.error)
            self._safe_notify(summary)
            return summary

        with self._lock:
            self._stats["scans_ok"] += 1

        # Whitelist check
        allowed = True
        if self._mode == "whitelist":
            if self._db is None:
                logger.warning("Mode=whitelist nhung db=None -> deny tat ca")
                allowed = False
            else:
                try:
                    allowed = bool(self._db.is_whitelisted(result.plate_number))
                except Exception as e:
                    logger.exception("is_whitelisted fail: %s", e)
                    allowed = False
        summary["allowed"] = allowed

        if not allowed:
            with self._lock:
                self._stats["denied"] += 1
            logger.warning(
                "Trigger DENIED: plate %s khong trong whitelist",
                result.plate_number,
            )
            self._safe_notify(summary)
            return summary

        # Allowed: log DB + open barrier
        if self._db is not None:
            try:
                self._db.log_entry(
                    result.plate_number,
                    self._action,
                    result.image_path or "",
                )
                summary["logged"] = True
            except Exception as e:
                logger.exception("db.log_entry fail: %s", e)

        if self._barrier is not None:
            try:
                self._barrier.open_barrier()
                summary["opened"] = True
                with self._lock:
                    self._stats["opened"] += 1
                logger.info(
                    "Trigger OK: plate=%s opened barrier (auto close after hold_time)",
                    result.plate_number,
                )
            except Exception as e:
                logger.exception("barrier.open_barrier fail: %s", e)
        else:
            logger.warning("Trigger: barrier=None, KHONG mo (plate=%s allowed)",
                           result.plate_number)

        self._safe_notify(summary)
        return summary

    def _safe_notify(self, summary: dict) -> None:
        if self._notify is None:
            return
        try:
            self._notify(summary)
        except Exception as e:
            logger.warning("notify_callback raise: %s", e)
