from PIL import Image
import cv2
import torch
import math 
import function.utils_rotate as utils_rotate
from IPython.display import display
import warnings
import os
import glob
import shutil
import time
import argparse
import function.helper as helper

# load model: try local `yolov5` repo first, fall back to GitHub `ultralytics/yolov5`
# suppress known FutureWarning from yolov5 about torch.cuda.amp.autocast
warnings.filterwarnings("ignore", category=FutureWarning, message=r".*torch.cuda.amp.autocast.*")
try:
    yolo_LP_detect = torch.hub.load('yolov5', 'custom', path='model/LP_detector_nano_61.pt', force_reload=True, source='local')
    yolo_license_plate = torch.hub.load('yolov5', 'custom', path='model/LP_ocr_nano_62.pt', force_reload=True, source='local')
except (FileNotFoundError, Exception):
    yolo_repo = 'ultralytics/yolov5'
    # clear possible corrupted torch hub cache for yolov5 and retry
    try:
        cache_dir = os.path.join(os.path.expanduser('~'), '.cache', 'torch', 'hub')
        # remove master.zip and any ultralytics_yolov5_master* dirs
        master_zip = os.path.join(cache_dir, 'master.zip')
        if os.path.exists(master_zip):
            os.remove(master_zip)
        for p in glob.glob(os.path.join(cache_dir, 'ultralytics_yolov5_master*')):
            if os.path.isdir(p):
                shutil.rmtree(p)
            else:
                try:
                    os.remove(p)
                except OSError:
                    pass
    except Exception:
        pass

    try:
        yolo_LP_detect = torch.hub.load(yolo_repo, 'custom', path='model/LP_detector_nano_61.pt', force_reload=True, source='github')
        yolo_license_plate = torch.hub.load(yolo_repo, 'custom', path='model/LP_ocr_nano_62.pt', force_reload=True, source='github')
    except Exception as e:
        raise RuntimeError(
            "Failed to download/prepare yolov5 via torch.hub.\n"
            "Options: (1) delete the torch hub cache at ~/.cache/torch/hub and retry,\n"
            "(2) clone https://github.com/ultralytics/yolov5.git into this project folder,\n"
            "or (3) install the `ultralytics` package and update the script to use it.\n"
            f"Original error: {e}"
        ) from e

yolo_license_plate.conf = 0.60

prev_frame_time = 0
new_frame_time = 0

def open_camera(preferred=1, max_indices=4):
    # try preferred index first, then 0..max_indices-1
    indices = [preferred] + [i for i in range(max_indices) if i != preferred]
    for idx in indices:
        cam = cv2.VideoCapture(idx)
        if cam.isOpened():
            print(f"Opened camera index {idx}")
            return cam, idx
        cam.release()
    return None, None

# try to open a camera (preferred index 1, fallback to others)
vid, cam_index = open_camera(1, max_indices=4)
if vid is None:
    print("Error: no camera found. If you want to use a video file, change the source to a filename.")
    raise SystemExit(1)

# track previous detected plates so we only log on change
prev_read_plates = set()

while True:
    ret, frame = vid.read()
    if not ret or frame is None:
        print(f"Warning: failed to read frame from camera {cam_index}. Retrying...")
        time.sleep(0.1)
        continue
    
    plates = yolo_LP_detect(frame, size=640)
    list_plates = plates.pandas().xyxy[0].values.tolist()
    list_read_plates = set()
    for plate in list_plates:
        flag = 0
        x = int(plate[0]) # xmin
        y = int(plate[1]) # ymin
        w = int(plate[2] - plate[0]) # xmax - xmin
        h = int(plate[3] - plate[1]) # ymax - ymin  
        crop_img = frame[y:y+h, x:x+w]
        cv2.rectangle(frame, (int(plate[0]),int(plate[1])), (int(plate[2]),int(plate[3])), color = (0,0,225), thickness = 2)
        cv2.imwrite("crop.jpg", crop_img)
        rc_image = cv2.imread("crop.jpg")
        lp = ""
        for cc in range(0,2):
            for ct in range(0,2):
                lp = helper.read_plate(yolo_license_plate, utils_rotate.deskew(crop_img, cc, ct))
                if lp != "unknown":
                    list_read_plates.add(lp)
                    cv2.putText(frame, lp, (int(plate[0]), int(plate[1]-10)), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (36,255,12), 2)
                    flag = 1
                    break
            if flag == 1:
                break
    new_frame_time = time.time()
    fps = 1/(new_frame_time-prev_frame_time)
    prev_frame_time = new_frame_time
    if list_read_plates != prev_read_plates:
        ts = time.strftime('%Y-%m-%d %H:%M:%S')
        if list_read_plates:
            print(f"[{ts}] Plates: {', '.join(list_read_plates)}")
        else:
            print(f"[{ts}] Plates cleared")
        prev_read_plates = list_read_plates.copy()
    fps = int(fps)
    cv2.putText(frame, str(fps), (7, 70), cv2.FONT_HERSHEY_SIMPLEX, 3, (100, 255, 0), 3, cv2.LINE_AA)
    cv2.imshow('frame', frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

vid.release()
cv2.destroyAllWindows()