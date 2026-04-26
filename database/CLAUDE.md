# Database - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua database layer cho he thong PLsm.
KHONG dung SQLite - tat ca du lieu luu bang CSV files trong `data/`.

## Files

### db_manager.py
- `DatabaseManager` class: thread-safe CSV CRUD
- Module-level paths: `DATA_DIR`, `VEHICLES_FILE`, `LOG_FILE`, `SPOTS_FILE`
- 13 public methods (xem CLAUDE.md goc)
- Single `threading.Lock` bao ve tat ca doc/ghi
- CSV schemas:
  - `vehicles.csv`: plate_number, owner_name, registered_at
  - `parking_log.csv`: plate_number, action, image_path, timestamp
  - `parking_spots.csv`: id, label, is_occupied, x1, y1, x2, y2, updated_at

## Quy tac
- Moi method public phai acquire `self._lock` truoc khi doc/ghi CSV
- Active vehicles = plates co action cuoi cung la "IN" trong parking_log.csv
- `is_occupied` luu dang string "0"/"1" trong CSV
- Timestamps format: "%Y-%m-%d %H:%M:%S"
- Tests monkey-patch module-level path variables -> KHONG hardcode paths trong methods
