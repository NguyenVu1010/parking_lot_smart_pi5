"""Test IRTriggerHandler: cooldown + whitelist mode + barrier control + stats."""

import os
import sys
import threading
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.plate_scanner import IRTriggerHandler, ScanResult


# ---------- Mocks ----------

class MockScanner:
    """Scanner mock tra ScanResult config-able."""

    def __init__(self, plate=None, conf=0.9, error=None):
        self._plate = plate
        self._conf = conf
        self._error = error
        self.calls = []

    def scan_now(self, action="IN", log_to_db=True):
        self.calls.append({"action": action, "log_to_db": log_to_db})
        return ScanResult(
            success=True,
            plate_number=self._plate,
            confidence=self._conf,
            image_path=f"/tmp/{self._plate or 'none'}.jpg",
            error=self._error,
        )


class MockBarrier:
    def __init__(self, raise_on_open=False):
        self.opens = 0
        self._raise = raise_on_open

    def open_barrier(self):
        if self._raise:
            raise RuntimeError("servo fault")
        self.opens += 1


class MockDB:
    def __init__(self, whitelist=None, log_fail=False):
        self._whitelist = set(whitelist or [])
        self.log_calls = []
        self._log_fail = log_fail

    def is_whitelisted(self, plate):
        return plate in self._whitelist

    def log_entry(self, plate, action, image_path):
        if self._log_fail:
            raise RuntimeError("DB write fail")
        self.log_calls.append({"plate": plate, "action": action, "image_path": image_path})
        return True


# ---------- Tests ----------

def test_init_validates_args():
    """scanner=None / mode invalid / action invalid -> ValueError."""
    s = MockScanner()
    try:
        IRTriggerHandler(scanner=None)
        assert False, "should reject None scanner"
    except ValueError: pass
    try:
        IRTriggerHandler(scanner=s, mode="bad")
        assert False, "should reject invalid mode"
    except ValueError: pass
    try:
        IRTriggerHandler(scanner=s, action="ENTER")
        assert False, "should reject invalid action"
    except ValueError: pass
    print("[PASS] test_init_validates_args")


def test_no_plate_does_not_open_barrier():
    """Scanner tra plate=None -> KHONG mo barrier, KHONG log DB."""
    scanner = MockScanner(plate=None, error="no_plate")
    barrier = MockBarrier()
    db = MockDB()
    h = IRTriggerHandler(scanner, barrier, db, mode="all", cooldown=0)

    summary = h.trigger()
    assert summary["plate"] is None
    assert summary["opened"] is False
    assert summary["allowed"] is False
    assert barrier.opens == 0
    assert len(db.log_calls) == 0
    assert h.stats["no_plate"] == 1
    print("[PASS] test_no_plate_does_not_open_barrier")


def test_mode_all_opens_for_any_plate():
    """Mode='all' -> bat ky plate detect -> mo barrier + log DB."""
    scanner = MockScanner(plate="59A1-12345", conf=0.88)
    barrier = MockBarrier()
    db = MockDB()
    h = IRTriggerHandler(scanner, barrier, db, mode="all", action="IN", cooldown=0)

    summary = h.trigger()
    assert summary["plate"] == "59A1-12345"
    assert summary["allowed"] is True
    assert summary["opened"] is True
    assert summary["logged"] is True
    assert barrier.opens == 1
    assert db.log_calls == [{"plate": "59A1-12345", "action": "IN", "image_path": "/tmp/59A1-12345.jpg"}]
    print("[PASS] test_mode_all_opens_for_any_plate")


def test_mode_whitelist_denies_unknown():
    """Mode='whitelist' + plate KHONG trong DB -> deny, KHONG mo, KHONG log."""
    scanner = MockScanner(plate="UNKNOWN-XYZ", conf=0.9)
    barrier = MockBarrier()
    db = MockDB(whitelist=["59A1-12345", "30G-70516"])
    h = IRTriggerHandler(scanner, barrier, db, mode="whitelist", cooldown=0)

    summary = h.trigger()
    assert summary["allowed"] is False
    assert summary["opened"] is False
    assert summary["logged"] is False
    assert barrier.opens == 0
    assert h.stats["denied"] == 1
    print("[PASS] test_mode_whitelist_denies_unknown")


def test_mode_whitelist_allows_known():
    """Mode='whitelist' + plate trong DB -> allow + mo + log."""
    scanner = MockScanner(plate="59A1-12345", conf=0.92)
    barrier = MockBarrier()
    db = MockDB(whitelist=["59A1-12345"])
    h = IRTriggerHandler(scanner, barrier, db, mode="whitelist", cooldown=0)

    summary = h.trigger()
    assert summary["allowed"] is True
    assert summary["opened"] is True
    assert barrier.opens == 1
    assert len(db.log_calls) == 1
    print("[PASS] test_mode_whitelist_allows_known")


def test_cooldown_skips_rapid_triggers():
    """Trigger lien tiep trong cooldown window -> bo qua, return None."""
    scanner = MockScanner(plate="X", conf=0.9)
    barrier = MockBarrier()
    h = IRTriggerHandler(scanner, barrier, db=None, mode="all", cooldown=0.5)

    s1 = h.trigger()
    s2 = h.trigger()  # in cooldown -> None
    s3 = h.trigger()  # in cooldown -> None
    assert s1 is not None
    assert s2 is None
    assert s3 is None
    assert barrier.opens == 1
    assert h.stats["triggers"] == 1  # chi 1 lan thuc su xu ly

    time.sleep(0.55)
    s4 = h.trigger()
    assert s4 is not None
    assert barrier.opens == 2
    print("[PASS] test_cooldown_skips_rapid_triggers")


def test_no_db_in_whitelist_mode_denies_all():
    """db=None + mode=whitelist -> tat ca deny (safe default)."""
    scanner = MockScanner(plate="ANY", conf=0.9)
    barrier = MockBarrier()
    h = IRTriggerHandler(scanner, barrier, db=None, mode="whitelist", cooldown=0)

    summary = h.trigger()
    assert summary["allowed"] is False
    assert barrier.opens == 0
    print("[PASS] test_no_db_in_whitelist_mode_denies_all")


def test_no_barrier_logs_warning_but_doesnt_crash():
    """barrier=None + plate allowed -> log + summary opened=False, KHONG crash."""
    scanner = MockScanner(plate="X", conf=0.9)
    db = MockDB()
    h = IRTriggerHandler(scanner, barrier=None, db=db, mode="all", cooldown=0)

    summary = h.trigger()
    assert summary["allowed"] is True
    assert summary["opened"] is False
    assert summary["logged"] is True
    print("[PASS] test_no_barrier_logs_warning_but_doesnt_crash")


def test_db_log_failure_does_not_skip_barrier_open():
    """db.log_entry raise -> barrier van mo (action quan trong hon log)."""
    scanner = MockScanner(plate="X", conf=0.9)
    barrier = MockBarrier()
    db = MockDB(log_fail=True)
    h = IRTriggerHandler(scanner, barrier, db, mode="all", cooldown=0)

    summary = h.trigger()
    assert summary["allowed"] is True
    assert summary["opened"] is True
    assert summary["logged"] is False
    assert barrier.opens == 1
    print("[PASS] test_db_log_failure_does_not_skip_barrier_open")


def test_barrier_failure_does_not_crash():
    """barrier.open_barrier raise -> handler khong crash, opened=False trong summary."""
    scanner = MockScanner(plate="X", conf=0.9)
    barrier = MockBarrier(raise_on_open=True)
    h = IRTriggerHandler(scanner, barrier, db=None, mode="all", cooldown=0)

    summary = h.trigger()
    assert summary["allowed"] is True
    assert summary["opened"] is False
    print("[PASS] test_barrier_failure_does_not_crash")


def test_notify_callback_invoked():
    """notify_callback duoc goi voi summary dict."""
    received = []
    scanner = MockScanner(plate="Z", conf=0.8)
    h = IRTriggerHandler(
        scanner, barrier=None, db=None, mode="all", cooldown=0,
        notify_callback=received.append,
    )
    h.trigger()
    assert len(received) == 1
    assert received[0]["plate"] == "Z"
    print("[PASS] test_notify_callback_invoked")


def test_notify_callback_failure_doesnt_crash():
    """notify raise -> handler tiep tuc, log warning."""
    def bad_notify(s): raise RuntimeError("bad notify")
    scanner = MockScanner(plate="Z", conf=0.8)
    h = IRTriggerHandler(
        scanner, barrier=None, db=None, mode="all", cooldown=0,
        notify_callback=bad_notify,
    )
    summary = h.trigger()
    assert summary is not None
    print("[PASS] test_notify_callback_failure_doesnt_crash")


def test_concurrent_triggers_thread_safe():
    """8 threads goi trigger song song -> stats dem chinh xac, khong race."""
    scanner = MockScanner(plate="P", conf=0.9)
    barrier = MockBarrier()
    db = MockDB()
    h = IRTriggerHandler(scanner, barrier, db, mode="all", cooldown=0)

    def worker():
        for _ in range(5):
            h.trigger()

    ts = [threading.Thread(target=worker) for _ in range(8)]
    for t in ts: t.start()
    for t in ts: t.join()

    # All triggers go through (cooldown=0)
    assert h.stats["triggers"] == 40
    assert h.stats["scans_ok"] == 40
    assert h.stats["opened"] == 40
    assert barrier.opens == 40
    print(f"[PASS] test_concurrent_triggers_thread_safe ({h.stats['triggers']} triggers)")


def test_callable_interface():
    """handler() alias cua handler.trigger() de dung lam IR callback."""
    scanner = MockScanner(plate="X", conf=0.9)
    h = IRTriggerHandler(scanner, barrier=None, db=None, mode="all", cooldown=0)
    s = h()
    assert s is not None
    assert s["plate"] == "X"
    print("[PASS] test_callable_interface")


if __name__ == "__main__":
    print("=== IRTriggerHandler Tests ===")
    test_init_validates_args()
    test_no_plate_does_not_open_barrier()
    test_mode_all_opens_for_any_plate()
    test_mode_whitelist_denies_unknown()
    test_mode_whitelist_allows_known()
    test_cooldown_skips_rapid_triggers()
    test_no_db_in_whitelist_mode_denies_all()
    test_no_barrier_logs_warning_but_doesnt_crash()
    test_db_log_failure_does_not_skip_barrier_open()
    test_barrier_failure_does_not_crash()
    test_notify_callback_invoked()
    test_notify_callback_failure_doesnt_crash()
    test_concurrent_triggers_thread_safe()
    test_callable_interface()
    print("\n=== All IR trigger tests passed ===")
