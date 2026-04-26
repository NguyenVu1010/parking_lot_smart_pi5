"""Mock camera - cycle qua anh trong thu muc, dung cho debug mode."""

import glob
import logging
import os
import threading
import time

import cv2
import numpy as np

from modules.camera_manager.base import BaseCamera

logger = logging.getLogger(__name__)


class MockCamera(BaseCamera):
    """Camera gia: doc anh tu thu muc, cycle nhu video.

    Drop-in replacement cua USBCamera trong debug mode.

    Parameters
    ----------
    images_dir : str
        Thu muc chua .jpg/.jpeg/.png/.bmp.
    resolution : tuple[int, int]
        Resize anh ve do phan giai nay.
    fps : float
        So frame/giay gia lap.
    """

    def __init__(self, images_dir: str, resolution: tuple[int, int] = (1280, 720),
                 fps: float = 2.0) -> None:
        super().__init__(resolution)
        self._images_dir = images_dir
        self._fps = fps

        patterns = ["*.jpg", "*.jpeg", "*.png", "*.bmp"]
        self._paths: list[str] = []
        for p in patterns:
            self._paths.extend(sorted(glob.glob(os.path.join(images_dir, p))))

        if not self._paths:
            raise RuntimeError(f"No images found in {images_dir}")

        logger.info("MockCamera: %d images from %s (%.1f fps)",
                    len(self._paths), images_dir, fps)

        self._frame: np.ndarray | None = None
        self._lock = threading.Lock()
        self._running = True
        self._index = 0

        self._thread = threading.Thread(
            target=self._update,
            name="MockCamera",
            daemon=True,
        )
        self._thread.start()

    def _update(self) -> None:
        while self._running:
            path = self._paths[self._index]
            frame = cv2.imread(path)
            if frame is not None:
                frame = cv2.resize(frame, self.resolution)
                with self._lock:
                    self._frame = frame
                logger.debug("MockCamera: frame %d - %s", self._index, os.path.basename(path))
            self._index = (self._index + 1) % len(self._paths)
            time.sleep(1.0 / self._fps)

    def read(self) -> np.ndarray | None:
        with self._lock:
            if self._frame is None:
                return None
            return self._frame.copy()

    def release(self) -> None:
        self._running = False
        self._thread.join(timeout=5.0)
        logger.info("MockCamera released")


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    images_dir = sys.argv[1] if len(sys.argv) > 1 else "data/test_images/"
    cam = MockCamera(images_dir, resolution=(640, 480), fps=2)
    try:
        for _ in range(5):
            time.sleep(1)
            frame = cam.read()
            print("Got frame:", None if frame is None else frame.shape)
    finally:
        cam.release()
