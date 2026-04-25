# Module servo_controller - Huong dan cho sub-agent

## Pham vi
Dieu khien servo motor. API chinh: **ten servo + goc**. Mot instance = 1 servo.

## Cau truc
```
servo_controller/
├── __init__.py            # export BaseServoController, PWMServoController, BarrierServo
├── base.py                # BaseServoController (ABC) - API: name + set_angle()
├── pwm_servo.py           # PWMServoController - gpiozero.AngularServo impl
├── barrier_servo.py       # BarrierServo(PWMServoController) - open/close + timer
└── CLAUDE.md
```

## Class chinh

### `BaseServoController` (ABC)
- `__init__(name: str)`: validate name != empty
- `set_angle(angle: float)` (abstract): quay servo toi goc
- `current_angle` (property): goc hien tai, None neu chua set
- `cleanup()`: default no-op, override neu can

### `PWMServoController(BaseServoController)`
- `__init__(name, pin, min_angle=0, max_angle=180, min_pulse_width=0.5e-3, max_pulse_width=2.5e-3)`
- Dung `gpiozero.AngularServo`, stub mode khi khong co hardware
- `set_angle()`: clamp goc, apply len hardware, update `_current_angle`
- `cleanup()`: detach GPIO pin

### `BarrierServo(PWMServoController)` - use case chinh cho PLsm
- `__init__(name="barrier", pin=18, open_angle=90, close_angle=0, hold_time=5)`
- `open_barrier()`: `set_angle(open_angle)` + start `threading.Timer(hold_time, close_barrier)`
- `close_barrier()`: `set_angle(close_angle)` + cancel timer
- `cleanup()`: dong barrier ve close_angle truoc khi detach

## Quy tac mo rong
- Backend moi (I2C servo driver PCA9685, Dynamixel, ...) tao file `<name>_servo.py`
- Phai nhan `name` qua super().__init__(name)
- Phai implement `set_angle(angle)` toi thieu - la API generic cot loi
- Specialized servo (barrier, arm, gripper, ...) ke thua concrete impl (vd `PWMServoController`)
- KHONG hardcode goc trong subclass - nhan qua constructor

## Vi du su dung

```python
# Servo PWM generic
from modules.servo_controller import PWMServoController
s = PWMServoController(name="arm", pin=17)
s.set_angle(90)
s.cleanup()

# Barrier (use case chinh)
from modules.servo_controller import BarrierServo
b = BarrierServo(name="gate", pin=18, open_angle=90, close_angle=0, hold_time=5)
b.open_barrier()   # mo + auto-dong sau 5s
b.close_barrier() # dong thu cong
b.cleanup()
```
