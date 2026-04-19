# Module camera_manager - Huong dan cho sub-agent

## Pham vi
Module nguon hinh anh cho he thong PLsm. Cung cap interface thong nhat (`BaseCamera`) cho cac backend khac nhau (USB, RTSP, mock file...).

## Cau truc
```
camera_manager/
├── __init__.py         # export BaseCamera, USBCamera, MockCamera
├── base.py             # BaseCamera (ABC)
├── usb_camera.py       # USBCamera - OpenCV VideoCapture trong thread
├── mock_camera.py      # MockCamera - doc anh tu thu muc cho debug
└── CLAUDE.md
```

## Class chinh

### `BaseCamera` (ABC)
- `__init__(resolution)`: store `self.resolution`
- `read() -> np.ndarray | None` (abstract): non-blocking, tra frame moi nhat
- `release() -> None` (abstract): dung thread + giai phong

### `USBCamera(BaseCamera)`
- `__init__(device_id, resolution)`: mo `cv2.VideoCapture(device_id)`, start daemon thread
- Auto-reconnect sau `MAX_CONSECUTIVE_FAILS=30` lan fail lien tiep, thu `RECONNECT_ATTEMPTS=3` lan voi exponential backoff
- Raise `RuntimeError` neu khong mo duoc camera

### `MockCamera(BaseCamera)`
- `__init__(images_dir, resolution=(1280,720), fps=2.0)`: load tat ca .jpg/.jpeg/.png/.bmp, cycle qua chung
- Drop-in cua `USBCamera` cho debug mode
- Raise `RuntimeError` neu thu muc khong co anh

## Quy tac mo rong
- Backend moi (RTSP, IP cam, ...) tao file `<name>_camera.py` trong subdir nay, ke thua `BaseCamera`
- Dang ky vao `__init__.py` de re-export
- Phai chay duoc `__main__` doc lap
- Phai dung daemon thread (khong block main thread khi shutdown)
- Phai thread-safe (dung `threading.Lock` cho frame buffer)
