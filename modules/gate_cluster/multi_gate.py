"""MultiGateController - quan ly N cum cong theo ten.

Dung khi he thong co nhieu cum cong (vd gate_in + gate_out). Route command
theo ten, cleanup tap trung.
"""

import logging
import threading
from typing import Iterable, Optional

from modules.gate_cluster.base import BaseGateCluster

logger = logging.getLogger(__name__)


class MultiGateController:
    """Quan ly N cum cong (instance BaseGateCluster).

    Parameters
    ----------
    clusters : Iterable[BaseGateCluster], optional
        Danh sach cum cong khoi tao san.

    Notes
    -----
    Public method KHONG raise (tru add/remove sai kieu).
    Neu 1 cum fail trong bulk op, cac cum khac van duoc chay.
    """

    def __init__(
        self,
        clusters: Optional[Iterable[BaseGateCluster]] = None,
    ) -> None:
        self._clusters: dict[str, BaseGateCluster] = {}
        self._lock = threading.RLock()
        self._closed = False

        if clusters:
            for c in clusters:
                self.add(c)

    # ----- Registry -----

    def add(self, cluster: BaseGateCluster) -> None:
        """Them cum. Raise ValueError neu ten trung, TypeError neu sai kieu."""
        if self._closed:
            logger.warning("MultiGateController: add after close ignored")
            return
        if not isinstance(cluster, BaseGateCluster):
            raise TypeError(
                f"cluster phai la BaseGateCluster, "
                f"got {type(cluster).__name__}")
        with self._lock:
            if cluster.name in self._clusters:
                raise ValueError(
                    f"Cluster ten '{cluster.name}' da dang ky")
            self._clusters[cluster.name] = cluster
        logger.info("MultiGate: added '%s'", cluster.name)

    def remove(self, name: str) -> bool:
        """Xoa cum theo ten + cleanup. Return True neu co xoa."""
        with self._lock:
            c = self._clusters.pop(name, None)
        if c is None:
            return False
        try:
            c.cleanup()
        except Exception as e:
            logger.debug("MultiGate remove cleanup '%s': %s", name, e)
        logger.info("MultiGate: removed '%s'", name)
        return True

    def get(self, name: str) -> Optional[BaseGateCluster]:
        """Tra ve cum theo ten, None neu khong co."""
        with self._lock:
            return self._clusters.get(name)

    def names(self) -> list[str]:
        with self._lock:
            return list(self._clusters.keys())

    def __len__(self) -> int:
        with self._lock:
            return len(self._clusters)

    def __contains__(self, name: str) -> bool:
        with self._lock:
            return name in self._clusters

    # ----- Control -----

    def open(self, name: str) -> bool:
        if self._closed:
            return False
        c = self.get(name)
        if c is None:
            logger.warning("MultiGate: unknown cluster '%s'", name)
            return False
        try:
            return bool(c.open())
        except Exception as e:
            logger.warning("MultiGate open[%s]: %s", name, e)
            return False

    def close(self, name: str) -> bool:
        if self._closed:
            return False
        c = self.get(name)
        if c is None:
            logger.warning("MultiGate: unknown cluster '%s'", name)
            return False
        try:
            return bool(c.close())
        except Exception as e:
            logger.warning("MultiGate close[%s]: %s", name, e)
            return False

    def toggle(self, name: str) -> bool:
        if self._closed:
            return False
        c = self.get(name)
        if c is None:
            return False
        try:
            return bool(c.toggle())
        except Exception as e:
            logger.warning("MultiGate toggle[%s]: %s", name, e)
            return False

    def open_all(self) -> dict[str, bool]:
        with self._lock:
            names = list(self._clusters.keys())
        return {n: self.open(n) for n in names}

    def close_all(self) -> dict[str, bool]:
        with self._lock:
            names = list(self._clusters.keys())
        return {n: self.close(n) for n in names}

    def states(self) -> dict[str, str]:
        """Map {name -> state ('OPEN'|'CLOSED')}."""
        with self._lock:
            return {n: c.state for n, c in self._clusters.items()}

    def is_any_obstacle(self) -> bool:
        """True neu BAT KY cum nao co vat can."""
        with self._lock:
            clusters = list(self._clusters.values())
        return any(c.is_obstacle() for c in clusters if c.is_available())

    # ----- Lifecycle -----

    def cleanup(self) -> None:
        if self._closed:
            return
        self._closed = True
        with self._lock:
            clusters = list(self._clusters.values())
            self._clusters.clear()
        for c in clusters:
            try:
                c.cleanup()
            except Exception as e:
                logger.debug("MultiGate cleanup '%s': %s",
                             getattr(c, "name", "?"), e)
        logger.info("MultiGate cleanup complete (%d clusters).", len(clusters))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.cleanup()
        return False

    def __del__(self):
        try:
            self.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    import time

    from modules.gate_cluster.gate_cluster import GateCluster

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    with MultiGateController([
        GateCluster(name="gate_in",
                    servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=2),
        GateCluster(name="gate_out",
                    servo_pin=12, ir_pin=16,
                    red_led_pin=20, green_led_pin=21,
                    hold_time=2),
    ]) as gates:
        print("Registered:", gates.names())
        gates.open("gate_in")
        time.sleep(1)
        gates.open("gate_out")
        time.sleep(3)   # wait auto-close
        print("States:", gates.states())
