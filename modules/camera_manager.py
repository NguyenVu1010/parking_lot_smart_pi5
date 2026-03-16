"""Threaded USB camera manager for a smart parking system on Raspberry Pi 5."""

import glob
import logging
import os
import threading
import time

import cv2

logger = logging.getLogger(__name__)


class CameraStream:
    """Threaded wrapper around an OpenCV VideoCapture device.

    Opens a USB camera on a separate daemon thread that continuously grabs
    frames.  The latest frame is always available via the non-blocking
    ``read()`` method.

    Parameters
    ----------
    device_id : int
        V4L2 device index (e.g. 0 for /dev/video0).
    resolution : tuple[int, int]
        Desired capture resolution as ``(width, height)``.
    """

    def __init__(self, device_id: int, resolution: tuple[int, int]) -> None:
        self._device_id = device_id
        self._resolution = resolution

        self._cap = cv2.VideoCapture(device_id)
        if not self._cap.isOpened():
            raise RuntimeError(
                f"Cannot open camera device {device_id}"
            )

        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, resolution[0])
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, resolution[1])
        logger.info(
            "Camera %d opened at %dx%d",
            device_id,
            resolution[0],
            resolution[1],
        )

        self._frame = None
        self._lock = threading.Lock()
        self._running = True

        self._thread = threading.Thread(
            target=self._update,
            name=f"CameraStream-{device_id}",
            daemon=True,
        )
        self._thread.start()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _reconnect(self) -> bool:
        """Try to reopen the camera after a failure."""
        logger.info("Camera %d: attempting reconnect...", self._device_id)
        try:
            self._cap.release()
        except Exception:
            pass

        for attempt in range(1, 4):
            if not self._running:
                return False
            cap = cv2.VideoCapture(self._device_id)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._resolution[0])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._resolution[1])
                self._cap = cap
                logger.info("Camera %d: reconnected (attempt %d)",
                            self._device_id, attempt)
                return True
            cap.release()
            logger.warning("Camera %d: reconnect attempt %d failed",
                           self._device_id, attempt)
            time.sleep(2 * attempt)

        logger.error("Camera %d: reconnect failed after 3 attempts",
                     self._device_id)
        return False

    def _update(self) -> None:
        """Continuously read frames from the camera until stopped."""
        fail_count = 0
        MAX_CONSECUTIVE_FAILS = 30

        while self._running:
            ret, frame = self._cap.read()
            if not ret:
                fail_count += 1
                if fail_count >= MAX_CONSECUTIVE_FAILS:
                    logger.warning(
                        "Camera %d: %d consecutive failures, reconnecting...",
                        self._device_id, fail_count,
                    )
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

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def read(self):
        """Return the latest captured frame.

        This call is non-blocking.  If no frame has been captured yet,
        ``None`` is returned.

        Returns
        -------
        numpy.ndarray or None
            The most recent BGR frame, or ``None``.
        """
        with self._lock:
            return self._frame

    def release(self) -> None:
        """Stop the capture thread and release the camera resource."""
        self._running = False
        self._thread.join(timeout=5.0)
        self._cap.release()
        logger.info("Camera %d released", self._device_id)


class MockCameraStream:
    """Fake camera that cycles through test images from a directory.

    Provides the same ``read()`` / ``release()`` API as CameraStream,
    so it can be used as a drop-in replacement in debug mode.

    Parameters
    ----------
    images_dir : str
        Path to directory containing .jpg/.png test images.
    resolution : tuple[int, int]
        Target resolution to resize images to.
    fps : float
        Simulated frame rate (images per second).
    """

    def __init__(self, images_dir: str, resolution: tuple[int, int] = (1280, 720),
                 fps: float = 2.0) -> None:
        self._device_id = f"mock:{images_dir}"
        self._resolution = resolution
        self._fps = fps

        patterns = ["*.jpg", "*.jpeg", "*.png", "*.bmp"]
        self._paths = []
        for p in patterns:
            self._paths.extend(sorted(glob.glob(os.path.join(images_dir, p))))

        if not self._paths:
            raise RuntimeError(f"No images found in {images_dir}")

        logger.info("MockCamera: %d images from %s (%.1f fps)",
                     len(self._paths), images_dir, fps)

        self._frame = None
        self._lock = threading.Lock()
        self._running = True
        self._index = 0

        self._thread = threading.Thread(
            target=self._update,
            name="MockCameraStream",
            daemon=True,
        )
        self._thread.start()

    def _update(self) -> None:
        """Cycle through images at the configured FPS."""
        while self._running:
            path = self._paths[self._index]
            frame = cv2.imread(path)
            if frame is not None:
                frame = cv2.resize(frame, self._resolution)
                with self._lock:
                    self._frame = frame
                logger.debug("MockCamera: frame %d - %s",
                             self._index, os.path.basename(path))
            self._index = (self._index + 1) % len(self._paths)
            time.sleep(1.0 / self._fps)

    def read(self):
        """Return the current test frame."""
        with self._lock:
            return self._frame

    def release(self) -> None:
        """Stop the mock camera thread."""
        self._running = False
        self._thread.join(timeout=5.0)
        logger.info("MockCamera released")


# ----------------------------------------------------------------------
# Quick manual test
# ----------------------------------------------------------------------

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    DEVICE_IDS = [0, 2]
    RESOLUTION = (1280, 720)

    cameras: list[CameraStream] = []
    for dev_id in DEVICE_IDS:
        try:
            cam = CameraStream(device_id=dev_id, resolution=RESOLUTION)
            cameras.append(cam)
        except RuntimeError:
            logger.error("Skipping unavailable camera %d", dev_id)

    if not cameras:
        logger.error("No cameras available -- exiting")
        raise SystemExit(1)

    try:
        while True:
            for cam in cameras:
                frame = cam.read()
                if frame is None:
                    continue
                window = f"Camera {cam._device_id}"
                cv2.imshow(window, frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        for cam in cameras:
            cam.release()
        cv2.destroyAllWindows()
