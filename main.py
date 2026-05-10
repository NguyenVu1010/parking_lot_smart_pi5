"""PLsm - He thong bai do xe thong minh."""

import cv2
cv2.setNumThreads(2)  # Limit OpenCV concurrent cores -> giam peak CPU + power
from park_term import ParkTerm

if __name__ == "__main__":
    ParkTerm().run()
