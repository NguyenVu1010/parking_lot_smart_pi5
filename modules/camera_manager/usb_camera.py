"""USB camera implementation - threaded OpenCV VideoCapture.

Graceful degradation:
- Init KHONG raise neu camera chua cam. Set _available=False, thread van
  start va periodically thu open device tu noi (`PENDING_RETRY_INTERVAL` giay).
- `read()` tra None khi chua co frame. Caller (pipeline / scanner / web)
  da handle None safely.
- Khi device cam vao, thread tu open va bat dau capture - khong can restart app.
"""

import logging
import threading
import time

import cv2
import numpy as np

from modules.camera_manager.base import BaseCamera

logger = logging.getLogger(__name__)


class USBCamera(BaseCamera):
    """Threaded wrapper quanh OpenCV VideoCapture cho USB camera.

    - Init KHONG raise neu camera chua cam (graceful degradation).
    - Auto-reconnect sau MAX_CONSECUTIVE_FAILS lan doc fail lien tiep.
    - Khi camera khong available, periodic try mo lai moi
      PENDING_RETRY_INTERVAL giay.

    Parameters
    ----------
    device_id : int | str
        V4L2 device index (vd 0 cho /dev/video0) hoac path tuyet doi
        (vd "/dev/video0" hoac "/dev/cam_gate_in" - symlink tu udev rule
        de fix cong USB vat ly tuong ung role camera).
    resolution : tuple[int, int]
        Do phan giai mong muon (width, height).
    """

    MAX_CONSECUTIVE_FAILS = 30
    RECONNECT_ATTEMPTS = 3
    PENDING_RETRY_INTERVAL = 5.0   # giay giua cac lan thu open khi chua co cam

    def __init__(self, device_id, resolution: tuple[int, int],
                 fps: int = 30) -> None:
        super().__init__(resolution)
        # cv2.VideoCapture chap nhan int hoac str path. Gom rieng de log dep.
        if isinstance(device_id, str) and device_id.isdigit():
            device_id = int(device_id)
        self._device_id = device_id
        self._fps = max(1, min(60, int(fps)))

        self._cap = None
        self._frame: np.ndarray | None = None
        self._lock = threading.Lock()
        self._running = True
        self._available = False

        # Thu mo ngay - neu fail, thread se retry
        self._try_open_capture(log_level=logging.INFO)

        self._thread = threading.Thread(
            target=self._update,
            name=f"USBCamera-{device_id}",
            daemon=True,
        )
        self._thread.start()

    def _try_open_capture(self, log_level=logging.DEBUG) -> bool:
        """Thu mo VideoCapture. Return True neu OK. KHONG raise."""
        try:
            cap = cv2.VideoCapture(self._device_id)
            if not cap.isOpened():
                cap.release()
                logger.log(
                    log_level,
                    "Camera %s: chua mo duoc (device chua cam?)",
                    self._device_id,
                )
                return False
            # Latency optimization:
            # 1. Buffer 1 frame -> luon doc latest, khong stale
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            # 2. MJPG fourcc -> camera tu encode JPEG, Pi5 chi decode (giam CPU)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
            cap.set(cv2.CAP_PROP_FPS, self._fps)
            with self._lock:
                # Release cap cu neu co
                if self._cap is not None:
                    try:
                        self._cap.release()
                    except Exception:
                        pass
                self._cap = cap
                self._available = True
            logger.info(
                "Camera %s opened at %dx%d",
                self._device_id, self.resolution[0], self.resolution[1],
            )
            return True
        except Exception as e:
            logger.warning("Camera %s open exception: %s", self._device_id, e)
            return False

    def set_fps(self, fps: int) -> bool:
        """Doi FPS runtime (release + reopen cam, gay 1-2s gian doan)."""
        try:
            new_fps = max(1, min(60, int(fps)))
        except (TypeError, ValueError):
            logger.warning("set_fps invalid: %r", fps)
            return False
        if new_fps == self._fps:
            return True
        with self._lock:
            self._fps = new_fps
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None
                self._available = False
        # Reopen with new fps
        ok = self._try_open_capture(log_level=logging.INFO)
        logger.info("Camera %s set_fps=%d (reopen=%s)",
                    self._device_id, new_fps, ok)
        return ok

    def get_fps(self) -> int:
        return self._fps

    def is_available(self) -> bool:
        return self._available and self._running

    def _reconnect(self) -> bool:
        """Reconnect logic dung khi cap mo san nhung read fail lien tuc."""
        logger.info("Camera %s: attempting reconnect...", self._device_id)
        try:
            with self._lock:
                if self._cap is not None:
                    self._cap.release()
                    self._cap = None
                self._available = False
        except Exception:
            pass

        for attempt in range(1, self.RECONNECT_ATTEMPTS + 1):
            if not self._running:
                return False
            if self._try_open_capture(log_level=logging.INFO):
                logger.info(
                    "Camera %s: reconnected (attempt %d)",
                    self._device_id, attempt,
                )
                return True
            time.sleep(2 * attempt)

        logger.error(
            "Camera %s: reconnect failed after %d attempts, fall back to pending mode",
            self._device_id, self.RECONNECT_ATTEMPTS,
        )
        return False

    def _update(self) -> None:
        fail_count = 0
        while self._running:
            # Pending mode: chua co cap. Periodic thu open lai.
            if not self._available or self._cap is None:
                if self._try_open_capture():
                    fail_count = 0
                    continue
                # Cho moi PENDING_RETRY_INTERVAL giay
                slept = 0.0
                while slept < self.PENDING_RETRY_INTERVAL and self._running:
                    time.sleep(0.5)
                    slept += 0.5
                continue

            try:
                ret, frame = self._cap.read()
            except Exception as e:
                logger.debug("Camera %s read exception: %s", self._device_id, e)
                ret, frame = False, None

            if not ret:
                fail_count += 1
                if fail_count >= self.MAX_CONSECUTIVE_FAILS:
                    logger.warning(
                        "Camera %s: %d consecutive failures, reconnecting...",
                        self._device_id, fail_count,
                    )
                    if self._reconnect():
                        fail_count = 0
                    # Neu reconnect fail, _available=False -> vong sau vao pending mode
                else:
                    time.sleep(0.1)
                continue

            fail_count = 0
            with self._lock:
                self._frame = frame
            # Rate limit: sleep to honor self._fps regardless of CAP_PROP_FPS support
            time.sleep(max(0, 1.0 / max(1, self._fps) - 0.005))

    def read(self) -> np.ndarray | None:
        with self._lock:
            if self._frame is None:
                return None
            return self._frame.copy()

    def release(self) -> None:
        self._running = False
        self._thread.join(timeout=5.0)
        with self._lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None
            self._available = False
        logger.info("Camera %s released", self._device_id)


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
                time.sleep(0.1)
                continue
            cv2.imshow("USBCamera 0", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cam.release()
        cv2.destroyAllWindows()
