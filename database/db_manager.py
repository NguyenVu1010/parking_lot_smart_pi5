"""DatabaseManager - CSV-based database for PLsm parking system.

Thread-safe CRUD operations on 3 CSV files:
- vehicles.csv: whitelist of registered vehicles
- parking_log.csv: entry/exit event log
- parking_spots.csv: parking spot occupancy status

All public methods acquire a single threading.Lock to ensure safe
concurrent access from GateThread, ParkingThread, and WebThread.
"""

import csv
import logging
import os
import threading
from datetime import datetime

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(BASE_DIR, "data")
VEHICLES_FILE = os.path.join(DATA_DIR, "vehicles.csv")
LOG_FILE = os.path.join(DATA_DIR, "parking_log.csv")
SPOTS_FILE = os.path.join(DATA_DIR, "parking_spots.csv")

VEHICLES_HEADER = ["plate_number", "owner_name", "registered_at"]
LOG_HEADER = ["plate_number", "action", "image_path", "timestamp"]
SPOTS_HEADER = ["id", "label", "is_occupied", "x1", "y1", "x2", "y2", "updated_at"]

VALID_ACTIONS = {"IN", "OUT"}


class DatabaseManager:
    """CSV-based database manager with thread-safe operations."""

    def __init__(self):
        self._lock = threading.Lock()

    @staticmethod
    def _now():
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _read_csv(filepath):
        """Read CSV file and return list of dicts."""
        if not os.path.exists(filepath):
            return []
        with open(filepath, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return list(reader)

    @staticmethod
    def _write_csv(filepath, header, rows):
        """Write list of dicts to CSV file."""
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=header)
            writer.writeheader()
            writer.writerows(rows)

    @staticmethod
    def _append_csv(filepath, header, row):
        """Append a single row dict to CSV file."""
        with open(filepath, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=header)
            writer.writerow(row)

    @staticmethod
    def _create_csv_if_missing(filepath, header):
        """Create CSV file with header if it does not exist."""
        if not os.path.exists(filepath):
            with open(filepath, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(header)

    # ------------------------------------------------------------------
    # init_db / init_spots
    # ------------------------------------------------------------------

    def init_db(self):
        """Create data directory and CSV files with headers if missing."""
        with self._lock:
            os.makedirs(DATA_DIR, exist_ok=True)
            self._create_csv_if_missing(VEHICLES_FILE, VEHICLES_HEADER)
            self._create_csv_if_missing(LOG_FILE, LOG_HEADER)
            self._create_csv_if_missing(SPOTS_FILE, SPOTS_HEADER)
            logger.info("Database initialized in %s", DATA_DIR)

    def init_spots(self, spots):
        """Initialize parking spots from config list.

        Args:
            spots: list of dicts with keys id, label, x1, y1, x2, y2.
        """
        with self._lock:
            rows = []
            now = self._now()
            for s in spots:
                rows.append({
                    "id": s["id"],
                    "label": s["label"],
                    "is_occupied": "0",
                    "x1": s["x1"],
                    "y1": s["y1"],
                    "x2": s["x2"],
                    "y2": s["y2"],
                    "updated_at": now,
                })
            self._write_csv(SPOTS_FILE, SPOTS_HEADER, rows)
            logger.info("Initialized %d parking spots", len(rows))

    # ------------------------------------------------------------------
    # Vehicles (whitelist)
    # ------------------------------------------------------------------

    def add_vehicle(self, plate, owner_name):
        """Add vehicle to whitelist. Returns False if duplicate."""
        with self._lock:
            rows = self._read_csv(VEHICLES_FILE)
            for r in rows:
                if r["plate_number"] == plate:
                    logger.warning("Duplicate plate: %s", plate)
                    return False
            self._append_csv(VEHICLES_FILE, VEHICLES_HEADER, {
                "plate_number": plate,
                "owner_name": owner_name,
                "registered_at": self._now(),
            })
            logger.info("Added vehicle: %s (%s)", plate, owner_name)
            return True

    def remove_vehicle(self, plate):
        """Remove vehicle from whitelist. Returns False if not found."""
        with self._lock:
            rows = self._read_csv(VEHICLES_FILE)
            new_rows = [r for r in rows if r["plate_number"] != plate]
            if len(new_rows) == len(rows):
                logger.warning("Vehicle not found: %s", plate)
                return False
            self._write_csv(VEHICLES_FILE, VEHICLES_HEADER, new_rows)
            logger.info("Removed vehicle: %s", plate)
            return True

    def is_whitelisted(self, plate):
        """Check if plate is in the whitelist."""
        with self._lock:
            rows = self._read_csv(VEHICLES_FILE)
            return any(r["plate_number"] == plate for r in rows)

    def get_all_vehicles(self):
        """Return all whitelisted vehicles."""
        with self._lock:
            return self._read_csv(VEHICLES_FILE)

    # ------------------------------------------------------------------
    # Parking log
    # ------------------------------------------------------------------

    def log_entry(self, plate, action, image_path):
        """Log an IN or OUT event. Returns False if action is invalid."""
        if action not in VALID_ACTIONS:
            logger.warning("Invalid action '%s' for plate %s", action, plate)
            return False
        with self._lock:
            self._append_csv(LOG_FILE, LOG_HEADER, {
                "plate_number": plate,
                "action": action,
                "image_path": image_path,
                "timestamp": self._now(),
            })
            logger.info("Logged %s for %s", action, plate)
            return True

    def get_active_vehicles(self):
        """Return vehicles currently inside (last action = IN)."""
        with self._lock:
            rows = self._read_csv(LOG_FILE)
            # Track last action per plate
            last_action = {}
            for r in rows:
                last_action[r["plate_number"]] = r
            return [r for r in last_action.values() if r["action"] == "IN"]

    def is_vehicle_inside(self, plate):
        """Check if vehicle is currently parked (last action = IN)."""
        with self._lock:
            rows = self._read_csv(LOG_FILE)
            last_action = None
            for r in rows:
                if r["plate_number"] == plate:
                    last_action = r["action"]
            return last_action == "IN"

    def get_log(self, limit=30):
        """Return recent log entries (oldest first, up to limit)."""
        with self._lock:
            rows = self._read_csv(LOG_FILE)
            return rows[-limit:] if len(rows) > limit else rows

    # ------------------------------------------------------------------
    # Parking spots
    # ------------------------------------------------------------------

    def update_spot(self, spot_id, is_occupied):
        """Update occupancy status of a parking spot."""
        with self._lock:
            rows = self._read_csv(SPOTS_FILE)
            now = self._now()
            for r in rows:
                if str(r["id"]) == str(spot_id):
                    r["is_occupied"] = "1" if is_occupied else "0"
                    r["updated_at"] = now
                    break
            self._write_csv(SPOTS_FILE, SPOTS_HEADER, rows)

    def get_free_spots_count(self):
        """Return count of free (unoccupied) parking spots."""
        with self._lock:
            rows = self._read_csv(SPOTS_FILE)
            return sum(1 for r in rows if r["is_occupied"] == "0")

    def get_all_spots(self):
        """Return all parking spots with their status."""
        with self._lock:
            return self._read_csv(SPOTS_FILE)

    # ------------------------------------------------------------------
    # Clear / retention
    # ------------------------------------------------------------------

    def clear_log(self, older_than_days: int | None = None) -> int:
        """Xoa entries trong parking_log.csv.

        Args:
            older_than_days: None -> xoa SACH (manual full clear).
                             >0   -> chi xoa entries cu hon N ngay
                                     (auto retention).

        Returns:
            So entries da xoa.
        """
        with self._lock:
            rows = self._read_csv(LOG_FILE)
            before = len(rows)
            if older_than_days is None:
                kept = []
            else:
                from datetime import datetime, timedelta
                threshold = datetime.now() - timedelta(days=int(older_than_days))
                kept = []
                for r in rows:
                    try:
                        ts = datetime.strptime(r["timestamp"], "%Y-%m-%d %H:%M:%S")
                    except (ValueError, KeyError):
                        kept.append(r)
                        continue
                    if ts >= threshold:
                        kept.append(r)
            removed = before - len(kept)
            self._write_csv(LOG_FILE, LOG_HEADER, kept)
            logger.info(
                "clear_log: removed %d entries (older_than_days=%s)",
                removed, older_than_days,
            )
            return removed

    def clear_plates_dir(self, plates_dir: str, older_than_days: int | None = None) -> int:
        """Xoa anh trong thu muc plates_dir.

        Args:
            plates_dir: Duong dan thu muc anh bien so.
            older_than_days: None -> xoa SACH. >0 -> chi anh cu hon N ngay
                             (theo mtime).

        Returns:
            So file da xoa.
        """
        if not os.path.isdir(plates_dir):
            logger.warning("clear_plates_dir: %s khong ton tai", plates_dir)
            return 0
        removed = 0
        threshold = None
        if older_than_days is not None:
            import time as _t
            threshold = _t.time() - int(older_than_days) * 86400
        for fname in os.listdir(plates_dir):
            fpath = os.path.join(plates_dir, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                if threshold is not None and os.path.getmtime(fpath) >= threshold:
                    continue
                os.remove(fpath)
                removed += 1
            except OSError as e:
                logger.warning("clear_plates_dir: remove %s fail: %s", fpath, e)
        logger.info(
            "clear_plates_dir: removed %d files in %s (older_than_days=%s)",
            removed, plates_dir, older_than_days,
        )
        return removed

    def reset_spots(self) -> int:
        """Reset tat ca cho do ve trang thai trong (is_occupied='0').

        Returns:
            So spots da reset.
        """
        with self._lock:
            rows = self._read_csv(SPOTS_FILE)
            now = self._now()
            count = 0
            for r in rows:
                if r.get("is_occupied") != "0":
                    r["is_occupied"] = "0"
                    r["updated_at"] = now
                    count += 1
            self._write_csv(SPOTS_FILE, SPOTS_HEADER, rows)
            logger.info("reset_spots: %d spots reset to free", count)
            return count

    def clear_vehicles(self) -> int:
        """Xoa SACH whitelist (vehicles.csv). DANGER: irreversible."""
        with self._lock:
            rows = self._read_csv(VEHICLES_FILE)
            before = len(rows)
            self._write_csv(VEHICLES_FILE, VEHICLES_HEADER, [])
            logger.warning("clear_vehicles: removed %d whitelist entries", before)
            return before
