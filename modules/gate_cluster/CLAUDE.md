# Module gate_cluster - Huong dan cho sub-agent

## Pham vi
Module quan ly **cum cong** (gate cluster). Moi cum gom:
- **1 servo** (barrier mo/dong)
- **1 cam bien IR** (phat hien vat can/xe)
- **2 LED** (do = dong, xanh = mo)

He thong PLsm co **2 cum** (vd `gate_in` + `gate_out`). Module thiet ke de
**kế thừa** va tai su dung cho ca 2 (hoac N) cum thong qua:
1. Tao 2 instance `GateCluster(name=...)` voi pin khac nhau
2. Hoac subclass `GateCluster` de custom hanh vi (vd gate_out khong can
   safety hold vi xe chi ra)

## Cau truc
```
gate_cluster/
├── __init__.py          # export BaseGateCluster, GateCluster, IRSensor,
│                          StatusLED, MultiGateController
├── base.py              # BaseGateCluster (ABC) - API toi thieu
├── ir_sensor.py         # IRSensor (FC-51 / digital IR obstacle)
├── status_led.py        # StatusLED (cap do/xanh)
├── gate_cluster.py      # GateCluster - compose servo + IR + LED
├── multi_gate.py        # MultiGateController - quan ly N cum
└── CLAUDE.md
```

## Class chinh

### `BaseGateCluster` (ABC)
- `__init__(name)`: validate non-empty str
- `open() -> bool` (abstract)
- `close() -> bool` (abstract)
- `is_obstacle() -> bool` (abstract)
- `state` (property): "OPEN" | "CLOSED"
- `toggle() -> bool`
- `on_obstacle(callback) -> bool`: default no-op
- `is_available() -> bool`
- `cleanup()` / context manager / `__del__`

### `GateCluster(BaseGateCluster)` (concrete, full-featured)
- Constructor:
  ```
  GateCluster(name, servo_pin, ir_pin, red_led_pin, green_led_pin,
              open_angle=90, close_angle=0, hold_time=5,
              ir_invert=False, ir_bounce_time=0.02,
              safety_hold_on_obstacle=True)
  ```
- Compose: `BarrierServo` + `IRSensor` + `StatusLED`
- `open()`: servo -> open_angle, LED xanh on, start auto-close timer
- `close()`: servo -> close_angle, LED do on. **Bi block neu IR trigger** khi
  `safety_hold_on_obstacle=True` -> auto retry sau 1s
- `is_obstacle()`: poll IR sensor
- `on_obstacle(callback)`: subscribe IR event (nhieu callback OK)
- Thread-safe: RLock cho state + timer_lock cho race
- Idempotent cleanup: cancel timer, off LED, close servo, close IR

### `IRSensor`
- Constructor: `(pin, invert=False, bounce_time=0.02)`
- Mac dinh FC-51: OUT LOW khi co vat can -> `invert=False` dung
- `is_triggered() -> bool`
- `when_triggered(callback)` / `when_released(callback)`
- Stub mode khi khong co gpiozero

### `StatusLED`
- Constructor: `(red_pin, green_pin, active_high=True)`
- `show_open()` / `show_closed()` / `show_warning()` / `off()`
- Stub mode khi khong co gpiozero

### `MultiGateController`
- `add(cluster)`: raise neu trung ten
- `remove(name)`: cleanup + remove
- `get(name)`, `names()`, `__len__`, `__contains__`
- `open(name)` / `close(name)` / `toggle(name)`
- `open_all() -> dict[name, bool]`
- `close_all() -> dict[name, bool]`
- `states() -> dict[name, "OPEN"|"CLOSED"]`
- `is_any_obstacle() -> bool`
- `cleanup()` idempotent + context manager

## Pattern ke thua cho 2 cum cong

### Cach 1: 2 instance voi config khac
```python
from modules.gate_cluster import MultiGateController, GateCluster

gates = MultiGateController([
    GateCluster(name="gate_in",
                servo_pin=18, ir_pin=17,
                red_led_pin=22, green_led_pin=23,
                hold_time=5),
    GateCluster(name="gate_out",
                servo_pin=12, ir_pin=16,
                red_led_pin=20, green_led_pin=21,
                hold_time=5,
                safety_hold_on_obstacle=False),   # xe ra khong can check
])
gates.open("gate_in")
```

### Cach 2: Subclass cho custom hanh vi
```python
class GateInCluster(GateCluster):
    """Cum vao - khong mo neu bai day."""
    def __init__(self, db, **kwargs):
        super().__init__(**kwargs)
        self._db = db

    def open(self) -> bool:
        if self._db.get_free_spots_count() <= 0:
            self._led.show_warning()   # chop 2 LED bao het cho
            return False
        return super().open()


class GateOutCluster(GateCluster):
    """Cum ra - auto open khi IR trigger (xe toi)."""
    def __init__(self, **kwargs):
        kwargs.setdefault("safety_hold_on_obstacle", False)
        super().__init__(**kwargs)
        self.on_obstacle(self.open)   # IR trigger -> auto open
```

## Luong lam viec

```
Trang thai CLOSED (mac dinh sau init):
    servo @ close_angle, LED do on, LED xanh off

open():
    cancel timer cu
    servo -> open_angle
    LED do off, LED xanh on
    state = OPEN
    start Timer(hold_time) -> khi het goi _auto_close -> close()

close() (manual hoac auto):
    cancel timer
    if safety_hold_on_obstacle and is_obstacle():
        -> block, schedule retry_close sau 1s
    else:
        servo -> close_angle
        LED xanh off, LED do on
        state = CLOSED

IR trigger (xe den gan):
    fan out cac callback dang ky qua on_obstacle(cb)
```

## Pin assignment khuyen nghi

| Cum | Servo | IR | LED do | LED xanh |
|-----|-------|-----|--------|----------|
| gate_in | 18 (PWM0) | 17 | 22 | 23 |
| gate_out | 12 (PWM0 alt) | 16 | 20 | 21 |

Tranh xung dot: I2C (GPIO 2,3), UART (14,15), 74HC595 (5,6,13).

## Wiring

**Servo**: 3 day (VCC 5V, GND, signal → GPIO pin).

**IR FC-51**: 3 day (VCC 3.3/5V, GND, OUT → GPIO pin).
Tan do vat can dieu chinh qua bien tro tren module.

**LED**: GPIO → [220-330R resistor] → anode LED → cathode → GND.
Neu dung LED common cathode da dong module, chi can 2 GPIO + GND + VCC.

## Robustness

- Public method KHONG raise
- Init validation: pin trung, name, angles, hold_time, bounce_time
- Thread-safe: RLock cho state, Timer lock cho race
- Timer race: `cleanup` cancel + join timer truoc khi close GPIO
- Safety: `close()` bi block khi IR trigger (tranh ket xe), auto retry
- Idempotent cleanup: an toan goi tu __del__/finally/2x
- Context manager support
- Stub mode khi gpiozero khong co -> no-op public methods
- Tung component (servo, IR, LED) co cleanup rieng, fault 1 cai khong
  block cleanup cai khac

## Test

```bash
python3 tests/test_gate_cluster.py        # unit test stub mode
python3 tools/test_gate_cluster_hardware.py --scan   # (neu can)
python3 tools/test_gate_cluster_hardware.py gate_in  # chay demo 1 cum
python3 tools/test_gate_cluster_hardware.py gate_both   # demo 2 cum
```
