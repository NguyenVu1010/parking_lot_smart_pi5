"""OnDemandPlateScanner: trigger-based scanner gop camera + recognizer + DB log."""

from __future__ import annotations

import base64
import logging
import threading

import cv2

from modules.plate_scanner.base import BasePlateScanner, ScanResult

logger = logging.getLogger(__name__)


class OnDemandPlateScanner(BasePlateScanner):
    """Scanner kich hoat tu trigger ngoai (HTTP, IR sensor, GPIO button, CLI).

    Khong chay loop, khong giu thread - moi `scan_now()` la 1 lan goi sync.

    Parameters
    ----------
    camera : BaseCamera
        Camera nguon hinh (vd cam_gate). KHONG duoc None.
    recognizer : BasePlateRecognizer
        Recognizer da khoi tao (vd Yolov5Recognizer). KHONG duoc None.
    db : DatabaseManager | None
        Optional. Neu co va `log_to_db=True`, scan thanh cong se ghi vao
        parking_log.csv qua `db.log_entry(plate, action, image_path)`.
    encode_jpeg : bool
        Co encode frame + plate ra base64 JPEG cho UI khong (default True).
        Tat de tiet kiem CPU neu caller chi can plate string.
    jpeg_quality : int
        Chat luong JPEG khi encode b64 (1-100, default 80).
    """

    def __init__(
        self,
        camera,
        recognizer,
        db=None,
        encode_jpeg: bool = True,
        jpeg_quality: int = 80,
    ) -> None:
        if camera is None:
            raise ValueError("OnDemandPlateScanner: camera khong duoc None")
        if recognizer is None:
            raise ValueError("OnDemandPlateScanner: recognizer khong duoc None")
        self._camera = camera
        self._recognizer = recognizer
        self._db = db
        self._encode_jpeg = encode_jpeg
        self._jpeg_quality = max(1, min(100, jpeg_quality))
        self._lock = threading.Lock()  # serialize concurrent scan_now calls

    def is_available(self) -> bool:
        # Camera khong co API standard de check live, chi check recognizer
        rec_ok = getattr(self._recognizer, "is_available", lambda: True)()
        return bool(rec_ok)

    def _encode_b64(self, img) -> str | None:
        if img is None or not self._encode_jpeg:
            return None
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality])
        if not ok:
            return None
        return base64.b64encode(buf).decode("ascii")

    def scan_now(self, action: str = "IN", log_to_db: bool = True) -> ScanResult:
        with self._lock:
            return self._scan_inner(action=action, log_to_db=log_to_db)

    def _scan_inner(self, action: str, log_to_db: bool) -> ScanResult:
        frame = self._camera.read()
        if frame is None:
            logger.warning("scan_now: camera khong tra frame")
            return ScanResult(success=False, error="no_frame")

        # Pipeline `recognize()` trong base recognizer: detect -> crop -> OCR -> save
        try:
            rec_result = self._recognizer.recognize(frame)
        except Exception as e:
            logger.exception("scan_now: recognizer.recognize() raise: %s", e)
            return ScanResult(
                success=False,
                error=f"recognizer_error: {e}",
                frame_b64=self._encode_b64(frame),
            )

        if rec_result is None:
            return ScanResult(
                success=True,
                error="no_plate",
                frame_b64=self._encode_b64(frame),
            )

        # Defensive: dict shape phai co plate_number + confidence theo
        # BasePlateRecognizer.recognize() contract, nhung dung .get() de
        # khong KeyError neu backend custom tra dict thieu key.
        plate_number = rec_result.get("plate_number")
        if not plate_number:
            return ScanResult(
                success=True, error="no_plate",
                frame_b64=self._encode_b64(frame),
            )
        try:
            confidence = float(rec_result.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        image_path = rec_result.get("image_path")

        # Annotate frame neu can encode b64
        annotated = frame
        plate_img = None
        if self._encode_jpeg:
            annotated = frame.copy()
            cv2.putText(
                annotated, f"{plate_number} ({confidence:.0%})",
                (12, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2,
            )
            if image_path:
                plate_img = cv2.imread(image_path)
                if plate_img is None:
                    logger.warning("scan_now: khong doc duoc plate image %s", image_path)

        # Optional: log vao DB
        logged = False
        if log_to_db and self._db is not None:
            try:
                logged = self._db.log_entry(plate_number, action, image_path or "")
            except Exception as e:
                logger.exception("scan_now: db.log_entry fail: %s", e)
                logged = False

        return ScanResult(
            success=True,
            plate_number=plate_number,
            confidence=confidence,
            image_path=image_path,
            frame_b64=self._encode_b64(annotated),
            plate_b64=self._encode_b64(plate_img) if plate_img is not None else None,
            extra={"logged": logged, "action": action if logged else None},
        )


if __name__ == "__main__":
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    if len(sys.argv) < 2:
        print("Usage: python -m modules.plate_scanner.on_demand_scanner <image_path>")
        sys.exit(1)

    from modules.camera_manager import MockCamera
    from modules.plate_recognition import create_recognizer

    img_path = sys.argv[1]
    if not os.path.isfile(img_path):
        print(f"Khong thay file: {img_path}")
        sys.exit(2)

    img_dir = os.path.dirname(os.path.abspath(img_path)) or "."
    cam = MockCamera(images_dir=img_dir, fps=1.0)
    rec = create_recognizer("yolov5", plates_dir="/tmp/plsm_scanner_demo/")
    scanner = OnDemandPlateScanner(camera=cam, recognizer=rec, db=None)

    result = scanner.scan_now(log_to_db=False)
    d = result.to_dict()
    d.pop("frame", None)
    d.pop("plate_image", None)
    print("ScanResult:", d)
