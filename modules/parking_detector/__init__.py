"""Parking detector - phat hien cho trong/da do tu camera toan canh."""

from modules.parking_detector.base import BaseParkingDetector
from modules.parking_detector.edge_detector import EdgeParkingDetector

__all__ = ["BaseParkingDetector", "EdgeParkingDetector"]
