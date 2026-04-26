"""USB camera implementation - threaded OpenCV VideoCapture."""

import logging
import threading
import time

import cv2
import numpy as np

from modules.camera_manager.base import BaseCamera

logger = logging.getLogger(__name__)


class USBCamera(BaseCamera):
    """Threaded wrapper quanh OpenCV VideoCapture cho USB camera.

    Tu dong reconnect sau MAX_CONSECUTIVE_FAILS lan doc fail lien tiep.

    Parameters
    ----------
    device_id : int
        V4L2 device index (vd 0 cho /dev/video0).
    resolution : tuple[int, int]
        Do phan giai mong muon (width, height).
    """

    MAX_CONSECUTIVE_FAILS = 30
    RECONNECT_ATTEMPTS = 3

    def __init__(self, device_id: int, resolution: tuple[int, int]) -> None:
        super().__init__(resolution)
        self._device_id = device_id

        self._cap = cv2.VideoCapture(device_id)
        if not self._cap.isOpened():
            raise RuntimeError(f"Cannot open camera device {device_id}")

        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, resolution[0])
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, resolution[1])
        logger.info("Camera %d opened at %dx%d", device_id, resolution[0], resolution[1])

        self._frame: np.ndarray | None = None
        self._lock = threading.Lock()
        self._running = True

        self._thread = threading.Thread(
            target=self._update,
            name=f"USBCamera-{device_id}",
            daemon=True,
        )
        self._thread.start()

    def _reconnect(self) -> bool:
        logger.info("Camera %d: attempting reconnect...", self._device_id)
        try:
            self._cap.release()
        except Exception:
            pass

        for attempt in range(1, self.RECONNECT_ATTEMPTS + 1):
            if not self._running:
                return False
            cap = cv2.VideoCapture(self._device_id)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
                with self._lock:
                    self._cap = cap
                logger.info("Camera %d: reconnected (attempt %d)", self._device_id, attempt)
                return True
            cap.release()
            logger.warning("Camera %d: reconnect attempt %d failed", self._device_id, attempt)
            time.sleep(2 * attempt)

        logger.error("Camera %d: reconnect failed after %d attempts",
                     self._device_id, self.RECONNECT_ATTEMPTS)
        return False

    def _update(self) -> None:
        fail_count = 0
        while self._running:
            ret, frame = self._cap.read()
            if not ret:
                fail_count += 1
                if fail_count >= self.MAX_CONSECUTIVE_FAILS:
                    logger.warning("Camera %d: %d consecutive failures, reconnecting...",
                                   self._device_id, fail_count)
                    if self._reconnect():
                        fail_count = 0
                    else:
                        time.sleep(5)
                else:
                    time.sleep(0.1)
                continue

            fail_count = 0
            with self._lock:
                self._frame = frame

    def read(self) -> np.ndarray | None:
        with self._lock:
            if self._frame is None:
                return None
            return self._frame.copy()

    def release(self) -> None:
        self._running = False
        self._thread.join(timeout=5.0)
        self._cap.release()
        logger.info("Camera %d released", self._device_id)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    cam = USBCamera(device_id=0, resolution=(1280, 720))
    try:
        while True:
            frame = cam.read()
            if frame is None:
                continue
            cv2.imshow("USBCamera 0", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cam.release()
        cv2.destroyAllWindows()
