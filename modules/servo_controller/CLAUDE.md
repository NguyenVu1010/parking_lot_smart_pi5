# Module servo_controller - Huong dan cho sub-agent

## Pham vi
Dieu khien servo motor. API chinh: **ten servo + goc**. Mot instance = 1 servo.
Co lop `MultiServoController` de quan ly N servo cung luc.

## Cau truc
```
servo_controller/
├── __init__.py            # export: BaseServoController, PWMServoController,
│                          #         BarrierServo, MultiServoController
├── base.py                # ABC - API: name + set_angle() + lifecycle
├── pwm_servo.py           # gpiozero.AngularServo impl (robust)
├── barrier_servo.py       # BarrierServo(PWMServoController) - open/close + timer
├── multi_servo.py         # MultiServoController - quan ly N servo by-name
└── CLAUDE.md
```

## Class chinh

### `BaseServoController` (ABC)
- `__init__(name)`: validate non-empty str, strip spaces
- `set_angle(angle) -> bool` (abstract): **KHONG raise**, return success
- `current_angle` property
- `is_available() -> bool`
- `cleanup()`: idempotent
- `__enter__/__exit__`: context manager
- `__del__`: best-effort cleanup

### `PWMServoController(BaseServoController)`
- `__init__(name, pin, min_angle=0, max_angle=180, min_pulse_width=0.5e-3,
  max_pulse_width=2.5e-3, initial_angle=None, min_move_interval_s=0.0,
  retry_count=2, max_consecutive_failures=5)`
- Init validation: pin range [0, 255] + non-bool, min<max (angles), pulse widths
  duong + min<max, pulse <= 10ms (don vi giay check), retry_count >= 0,
  max_consecutive_failures >= 1.
- `set_angle(angle) -> bool`: coerce + clamp + retry + auto-degrade
- `detach() -> bool`: relax PWM ma khong dong pin
- `cleanup()`: detach + close GPIO, idempotent

### `BarrierServo(PWMServoController)`
- `__init__(name="barrier", pin=18, open_angle=90, close_angle=0,
  hold_time=5, **kwargs)`: kwargs forward sang PWMServoController
- Validate `hold_time >= 0`, `open_angle != close_angle`, clamp ca hai vao
  [min_angle, max_angle]
- `open_barrier() -> bool`, `close_barrier() -> bool`
- Auto-close timer (daemon) - cancel khi `open()` lai, `close()`, hoac cleanup
- `is_open` property

### `MultiServoController`
- `__init__(servos=None)`: khoi tao voi list servo (optional)
- `add(servo)`: raise ValueError neu trung ten, TypeError neu sai loai
- `remove(name) -> bool`: cleanup + remove
- `get(name) -> Optional[BaseServoController]`
- `set_angle(name, angle) -> bool`: route theo ten, catch exception
- `set_angles(dict) -> dict[name, bool]`: bulk set
- `set_all(angle) -> dict[name, bool]`: ap dung cho moi servo
- `names() / __len__ / __contains__`
- `all_available() / availability()`
- `cleanup()`: cleanup toan bo, idempotent
- Context manager support

## Tinh huong xau da lo (xem `tests/test_servo.py`)

### Input xau
- `angle = None, NaN, Inf, "abc", [], object()` -> `set_angle` return False
- `angle` out of range -> clamp
- `angle = True/False` (bool) -> 1.0/0.0 (Python semantic)
- `angle = "30"` -> 30.0
- `name = "", "   ", None, 123` -> init raise ValueError/TypeError
- `pin` sai kieu/range -> init raise
- `min_angle >= max_angle` -> init raise
- `pulse_width` sai don vi (ms thay vi s) -> init raise (cap 10ms)
- `hold_time < 0` / NaN -> init raise
- `open_angle == close_angle` -> init raise

### GPIO failures
- `gpiozero` khong co -> stub mode
- Pin factory khong tim thay -> stub mode
- `GPIOPinInUse` -> log error, stub mode
- `GPIODeviceClosed` mid-op -> set `_available=False`, khong crash
- Write fail transient -> retry `retry_count` lan
- Write fail `max_consecutive_failures` lien tiep -> auto-degrade
- Write success sau fail -> reset counter ve 0

### Concurrency
- Nhieu thread cung goi `set_angle` -> RLock, thread-safe
- `cleanup()` khi thread khac dang write -> lock timeout 1s, khong hang
- `cleanup()` 2+ lan -> idempotent
- Method goi sau `cleanup()` -> return False, khong raise

### BarrierServo timer races
- `open_barrier()` khi timer dang chay -> cancel + start timer moi
- `close_barrier()` khi timer dang chay -> cancel timer
- `cleanup()` khi timer dang chay -> cancel + join (timeout 1s)
- Timer fire sau `cleanup()` -> callback check `_closed`, no-op
- Concurrent `open/close` tu nhieu thread -> lock bao ve state

### MultiServoController
- Trung ten -> raise ValueError
- Non-`BaseServoController` -> raise TypeError
- 1 servo raise -> catch, cac servo khac van chay
- Bulk ops (set_all/set_angles) -> return dict, khong short-circuit
- Concurrent add/remove -> RLock, safe

### Rate limiting
- `min_move_interval_s > 0`: sleep neu 2 `set_angle` goi qua nhanh
- Dung de bao ve servo re-clock lien tuc

## Mo rong them backend

1. Tao file `<name>_servo.py` trong subdir nay
2. Ke thua `BaseServoController`, implement `set_angle(angle) -> bool`
3. Ap dung quy tac: KHONG raise tu public method, idempotent cleanup,
   thread-safe (lock khi ghi hardware)
4. Dang ky vao `__init__.py`, update CLAUDE.md nay

## Vi du su dung

```python
# 1 servo PWM generic
from modules.servo_controller import PWMServoController
with PWMServoController(name="arm", pin=17) as s:
    s.set_angle(90)

# Barrier
from modules.servo_controller import BarrierServo
with BarrierServo(name="gate", pin=18, hold_time=5) as b:
    b.open_barrier()    # auto-dong sau 5s
    time.sleep(6)

# Multi servo
from modules.servo_controller import MultiServoController, BarrierServo, PWMServoController
with MultiServoController([
    BarrierServo(name="gate_in", pin=18),
    BarrierServo(name="gate_out", pin=19),
    PWMServoController(name="cam_pan", pin=20),
]) as m:
    m.set_angle("cam_pan", 45)
    m.set_all(0)             # tat ca ve 0
    m.get("gate_in").open_barrier()
```

## Test
```bash
python3 tests/test_servo.py       # 29 tests robustness
```
