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
- `__init__(device_id, resolution)`: mo `cv2.VideoCapture(device_id)`, start daemon thread.
  `device_id` chap nhan `int` (vd `0` -> `/dev/video0`) HOAC `str` path
  (vd `/dev/video0`, `/dev/cam_gate_in` - symlink tu udev rule). Str path
  on dinh theo cong USB vat ly + survival reboot/hotplug.
- **KHONG raise** neu khong mo duoc -> set `_available=False`, thread se thu open lai moi `PENDING_RETRY_INTERVAL=5s` (graceful: cam vao sau khi app khoi dong se tu nhan)
- `is_available() -> bool`: True neu cap dang mo + read OK
- `read()` tra **copy** cua frame buffer (tranh race khi caller mutate); None neu pending mode
- Auto-reconnect sau `MAX_CONSECUTIVE_FAILS=30` lan fail lien tiep, thu `RECONNECT_ATTEMPTS=3` lan voi exponential backoff. Sau day fall back ve pending mode (period retry)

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
