"""Gate cluster module - servo + IR sensor + 2 status LEDs.

Moi cum cong = 1 BarrierServo + 1 IRSensor + 1 StatusLED (do + xanh).
N cum cong = N instance GateCluster hoac qua MultiGateController.

Pattern su dung:
    from modules.gate_cluster import GateCluster, MultiGateController

    gate_in = GateCluster(name="gate_in", servo_pin=18, ir_pin=17,
                         red_led_pin=22, green_led_pin=23)
    gate_in.open()   # -> servo mo, LED xanh sang
    gate_in.close()  # -> servo dong, LED do sang
"""

from modules.gate_cluster.base import (
    BaseGateCluster, STATE_OPEN, STATE_CLOSED,
)
from modules.gate_cluster.ir_sensor import IRSensor
from modules.gate_cluster.status_led import StatusLED
from modules.gate_cluster.gate_cluster import GateCluster
from modules.gate_cluster.multi_gate import MultiGateController

__all__ = [
    "BaseGateCluster",
    "STATE_OPEN", "STATE_CLOSED",
    "IRSensor",
    "StatusLED",
    "GateCluster",
    "MultiGateController",
]
