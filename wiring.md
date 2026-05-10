# Hướng dẫn đấu nối phần cứng — PLsm

> Tài liệu này dành cho người lắp ráp/kĩ thuật đi dây.
> Pi sử dụng: **Raspberry Pi 5 (header 40 chân)**.
> Pin tham chiếu kép: **BOARD (số chân vật lý)** + **BCM (số GPIO)**.
> File config (`config/config.yaml`) khai báo pin theo BCM.
> Đổi linh kiện sang chân khác → chỉ sửa `config.yaml`, KHÔNG sửa code.

## 1. Linh kiện cần có

| Loại | Số lượng | Ghi chú |
|---|---|---|
| Raspberry Pi 5 | 1 | Nguồn 5V/3A USB-C chính hãng |
| USB Camera UVC (≥720p) | 3 | gate_in, gate_out, overview |
| Servo SG90 / MG996R | 2 | 1 cho gate_in, 1 cho gate_out |
| IR FC-51 (cảm biến hồng ngoại) | 2 | active LOW khi có vật cản |
| LED 5 mm đỏ | 2 | báo trạng thái CLOSED |
| LED 5 mm xanh lá | 2 | báo trạng thái OPEN |
| Điện trở 220–330 Ω | 4 | nối tiếp với mỗi LED |
| Module UHMXE-595-2 (LED 7-seg + 74HC595) | 1+ | daisy-chain, common anode |
| LCD 16×2 + backpack I2C PCF8574 | 1 | **optional** (text chi tiết) |
| Jumper wire | nhiều | nam-cái + nam-nam |
| Breadboard hoặc PCB hàn | 1–2 | |
| Nguồn ngoài 5–6 V / 3 A | 1 | **bắt buộc** nếu dùng MG996R |

## 2. Sơ đồ chân Raspberry Pi 5 (BOARD)

Header 40 chân = **2 cột** (lẻ trái + chẵn phải), mỗi chân 1 vai trò RIÊNG BIỆT.

```
   CỘT TRÁI (lẻ)              CỘT PHẢI (chẵn)
 ───────────────────         ───────────────────
        3V3   [ 1]  ◄──────► [ 2]   5V               ← cấp nguồn 5V (IR/74HC595/LCD)
 GPIO 2 SDA   [ 3]  ◄──────► [ 4]   5V        ← LCD I2C SDA (optional)
 GPIO 3 SCL   [ 5]  ◄──────► [ 6]   GND       ← LCD I2C SCL (optional)
 GPIO 4       [ 7]  ◄──────► [ 8]   GPIO 14 TX
        GND   [ 9]  ◄──────► [10]   GPIO 15 RX
 GPIO 17  IR_IN ──► [11]  ◄──────► [12]   GPIO 18 ◄── SERVO_IN  (PWM0)
 GPIO 27       [13]  ◄──────► [14]   GND
 GPIO 22  LED_RED_IN ► [15]  ◄────► [16]   GPIO 23 ◄── LED_GREEN_IN
        3V3   [17]  ◄──────► [18]   GPIO 24
 GPIO 10 MOSI [19]  ◄──────► [20]   GND
 GPIO 9  MISO [21]  ◄──────► [22]   GPIO 25
 GPIO 11 SCLK [23]  ◄──────► [24]   GPIO 8  CE0
        GND   [25]  ◄──────► [26]   GPIO 7  CE1
 GPIO 0       [27]  ◄──────► [28]   GPIO 1
 GPIO 5  HC595_DATA ► [29]  ◄────► [30]   GND
 GPIO 6  HC595_CLK  ► [31]  ◄────► [32]   GPIO 12 ◄── SERVO_OUT (PWM0 alt)
 GPIO 13 HC595_LOAD ► [33]  ◄────► [34]   GND
 GPIO 19       [35]  ◄──────► [36]   GPIO 16 ◄── IR_OUT
 GPIO 26       [37]  ◄──────► [38]   GPIO 20 ◄── LED_RED_OUT
        GND   [39]  ◄──────► [40]   GPIO 21 ◄── LED_GREEN_OUT
```

⚠️ **Lưu ý**: Mỗi cặp `[N] ◄──────► [N+1]` là **2 chân vật lý KHÁC NHAU** nằm cạnh nhau trên header. Ví dụ pin 11 (BCM 17 = IR in) và pin 12 (BCM 18 = servo in) là 2 chân hoàn toàn riêng biệt.

(Hình màu chi tiết: https://pinout.xyz)

## 3. Bảng đấu nối tổng hợp

### 3.1 Cụm cổng VÀO `gate_in`

| Linh kiện | Pi BOARD | BCM | Chân linh kiện | Ghi chú |
|---|---:|---:|---|---|
| Servo signal | **12** | 18 | Vàng/Cam (Signal) | Hardware PWM0 |
| Servo +5V | 2 hoặc nguồn ngoài | — | Đỏ | MG996R: NGUỒN NGOÀI |
| Servo GND | 6 | — | Nâu/Đen | GND chung với Pi |
| IR FC-51 OUT | **11** | 17 | OUT | active LOW |
| IR FC-51 VCC | 4 (5V) | — | VCC | |
| IR FC-51 GND | 14 | — | GND | |
| LED đỏ +  (qua R 220Ω) | **15** | 22 | Anode (chân dài) | báo CLOSED |
| LED đỏ − | 9 (GND) | — | Cathode | |
| LED xanh + (qua R 220Ω) | **16** | 23 | Anode | báo OPEN |
| LED xanh − | 25 (GND) | — | Cathode | |

### 3.2 Cụm cổng RA `gate_out`

| Linh kiện | Pi BOARD | BCM | Chân linh kiện | Ghi chú |
|---|---:|---:|---|---|
| Servo signal | **32** | 12 | Vàng/Cam | PWM0 alt |
| Servo +5V | 2 hoặc nguồn ngoài | — | Đỏ | |
| Servo GND | 30 | — | Nâu/Đen | |
| IR FC-51 OUT | **36** | 16 | OUT | active LOW |
| IR FC-51 VCC | 4 (5V) | — | VCC | |
| IR FC-51 GND | 34 | — | GND | |
| LED đỏ +  (qua R 220Ω) | **38** | 20 | Anode | báo CLOSED |
| LED đỏ − | 39 (GND) | — | Cathode | |
| LED xanh + (qua R 220Ω) | **40** | 21 | Anode | báo OPEN |
| LED xanh − | 39 (GND) | — | Cathode | |

### 3.3 LED 7-segment (74HC595 daisy-chain)

```
 Pi GPIO          Module 1 (gần Pi)         Module 2 (xa Pi)
 -------          -----------------         ----------------
 BOARD 29 DATA → DATA       Q7' (out) → DATA       Q7' (NC)
 BOARD 31 CLK  → SH_CP                  → SH_CP
 BOARD 33 LOAD → ST_CP                  → ST_CP
 BOARD 2 (5V)  → VCC                    → VCC
 BOARD 6 GND   → GND                    → GND
```

| Tín hiệu | Pi BOARD | BCM | Tên chân 74HC595 |
|---|---:|---:|---|
| DATA | **29** | 5 | DS / SER |
| CLK | **31** | 6 | SH_CP / SRCLK |
| LOAD | **33** | 13 | ST_CP / RCLK |
| VCC | 2 hoặc 4 (5V) | — | VCC |
| GND | 6/9/14/20/25/30/34/39 | — | GND |

Module **UHMXE-595-2** là **common anode** → `config.yaml`:
```yaml
led_7_segment:
  common_anode: true
  num_digits: 2          # số digit của chuỗi (2 module = 2 digit)
  reverse_order: false   # đảo true nếu thứ tự digit ngược
```

### 3.4 LCD 16×2 I²C (optional)

LCD sử dụng giao thức **I²C** thông qua module **backpack PCF8574** hàn sẵn phía sau LCD HD44780, giảm từ 16 chân xuống còn **4 chân duy nhất** (VCC, GND, SDA, SCL).

#### Sơ đồ đấu nối

```
       Raspberry Pi 5                LCD 1602 + PCF8574 backpack
       ─────────────                 ─────────────────────────
       BOARD 2 (5V)  ──────────────► VCC
       BOARD 6 (GND) ──────────────► GND
       BOARD 3 (GPIO 2, SDA) ──────► SDA
       BOARD 5 (GPIO 3, SCL) ──────► SCL
```

#### Bảng pin chi tiết

| Tín hiệu | Pi BOARD | BCM | LCD pin (PCF8574) | Ghi chú |
|---|---:|---:|---|---|
| SDA | **3** | 2 | SDA | Data line, Pi có pull-up 1.8kΩ nội |
| SCL | **5** | 3 | SCL | Clock line, Pi có pull-up 1.8kΩ nội |
| VCC | 2 (5V) | — | VCC | LCD HD44780 cần 5V (KHÔNG dùng 3.3V) |
| GND | 6 | — | GND | |

⚠️ **Tuyệt đối KHÔNG cấp 3.3V** cho VCC — LCD sẽ hiện mờ/không lên. PCF8574 backpack dùng MOSFET level-shifter cho phép Pi 3.3V driver SDA/SCL điều khiển 5V LCD an toàn.

#### Bước 1: Bật I²C trên Pi

```bash
sudo raspi-config
# → 3 Interface Options → I5 I2C → Yes → OK
sudo reboot
```

Hoặc 1 lệnh:
```bash
sudo raspi-config nonint do_i2c 0
sudo reboot
```

#### Bước 2: Kiểm tra LCD detect

```bash
sudo apt install -y i2c-tools   # nếu chưa có
sudo i2cdetect -y 1
```

Output mong đợi (ví dụ với 0x27):
```
     0  1  2  3  4  5  6  7  8  9  a  b  c  d  e  f
00:                         -- -- -- -- -- -- -- --
10: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
20: -- -- -- -- -- -- -- 27 -- -- -- -- -- -- -- --   ← LCD đây
30: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
...
```

| Address | Backpack model | Note |
|---|---|---|
| `0x27` | PCF8574 (most common) | Hàng phổ biến nhất ở VN |
| `0x3F` | PCF8574A | Phiên bản mới hơn |
| `0x20` | PCF8574 với A0=0,A1=0,A2=0 | Hiếm |

Không thấy gì → kiểm tra: dây có đúng pin? VCC = 5V không? I²C đã enable chưa?

#### Bước 3: Cấu hình `config/config.yaml`

```yaml
lcd:
  enabled: true
  i2c_bus: 1            # I2C-1 default trên Pi5 (pin 3, 5)
  address: 0x27         # đổi thành 0x3F nếu i2cdetect báo vậy
  cols: 16
  rows: 2
  backlight: true
```

#### Bước 4: Test phần cứng

```bash
python3 tools/test_lcd_hardware.py
```

Hiển thị mong đợi: chữ "PLsm" rồi "Hello!" + đếm số.

#### Tweak độ tương phản

Trên backpack PCF8574 có **biến trở xanh nhỏ** (potentiometer). Nếu LCD lên backlight nhưng không thấy chữ → xoay biến trở:
- Xoay theo chiều kim đồng hồ → chữ rõ hơn
- Quá xa → chữ bị tối/hiển thị block xám đậm

Lý tưởng: chữ đen rõ trên nền xanh sáng.

#### Pull-up I²C cho cable dài

Pi 5 có pull-up nội 1.8kΩ trên SDA/SCL — đủ cho cable ≤30cm. Nếu cable dài hơn (1-2m) hoặc nhiễu cao → thêm điện trở pull-up ngoài **4.7kΩ** từ SDA→3.3V và SCL→3.3V (KHÔNG phải 5V).

#### Code module

`modules/lcd_display/i2c_lcd.py` — class `I2CLCD` dùng `smbus2` library. Graceful degradation: thiếu thư viện hoặc không detect được LCD → log warn, app vẫn chạy bình thường (chỉ không hiển thị LCD).

### 3.5 USB Camera (3 cái)

Cắm 3 camera vào 3 cổng USB bất kỳ trên Pi5 (4 cổng: 2 USB 3.0 xanh + 2 USB 2.0 đen).

**Chạy 1 lần** wizard map cổng vật lý → role:
```bash
sudo bash setup.sh --udev
```

Wizard:
1. Yêu cầu rút TẤT CẢ camera
2. Cắm từng cam theo role: `gate_in → gate_out → overview`
3. Sinh `/etc/udev/rules.d/99-parking-cameras.rules`

Sau đó có symlink ổn định:
- `/dev/cam_gate_in`
- `/dev/cam_gate_out`
- `/dev/cam_overview`

Reboot/hotplug vẫn giữ đúng mapping.

`config.yaml`:
```yaml
cameras:
  gate_in:
    device_id: /dev/cam_gate_in
  gate_out:
    device_id: /dev/cam_gate_out
  overview:
    device_id: /dev/cam_overview
```

## 4. Sơ đồ tổng thể

```
                          +-----------+
                          |   Pi 5    |
                          |  40-pin   |
                          +-----+-----+
                                |
    +---------------+-----------+-----------+----------------+
    |               |                       |                |
[gate_in cluster] [LED 7-seg]    [gate_out cluster]   [LCD I2C optional]
servo+IR+2LED     74HC595 ×N      servo+IR+2LED       (1 LCD 16x2)
    |                                       |
+---+---+                               +---+---+
| USB   |                               | USB   |          [USB cam_overview]
|cam_in |                               |cam_out|                |
+---+---+                               +---+---+                |
    +-------------- USB --→ Pi 5 ←-- USB ---+--------- USB ------+
```

Tất cả USB camera cắm trực tiếp vào Pi5 (KHÔNG dùng USB hub — gây sụt áp/nhiễu).

## 5. Cấp nguồn

### 5.1 Tổng quan tải tiêu thụ

| Linh kiện | Áp | Dòng tiêu thụ | Nguồn |
|---|---|---:|---|
| Pi 5 | 5V | 1.5 A typical, 3 A peak | **USB-C 5V/5A chính hãng (27W)** |
| USB Camera ×3 | 5V | ~1200 mA tổng | USB ports Pi5 |
| Servo SG90 ×2 | 5V | 200 mA idle, 600 mA peak/con | Pi 5V (qua mạch protection) |
| Servo MG996R ×2 | 5-6V | 500 mA idle, 2.5 A stall/con | **Nguồn ngoài bắt buộc** |
| IR FC-51 ×2 | 5V | 60 mA tổng | Pi 5V (BOARD 4) |
| 74HC595 module ×N | 5V | 75-150 mA | Pi 5V (BOARD 2 hoặc 4) |
| LCD I²C 16×2 | 5V | 50 mA | Pi 5V (BOARD 2) |
| LED 5mm + R 220Ω ×4 | 3.3V | 40 mA tổng | GPIO output (sink/source) |

### 5.2 Kiến trúc đề xuất — **1 PSU duy nhất** (cho SG90)

```
                Pi 5 PSU 5V/5A USB-C (27W chính hãng)
                              │
                              ▼
                      ┌───────────────┐
                      │     Pi 5      │
                      │  5V rail (~2A dư)│
                      └───┬───────┬───┘
                          │       │
              ┌───────────┘       └────────┐
              │                            │
       Light loads             [Mạch protection cho servo]
              │                            │
   ┌──────┬───┴──┬─────┬────┐    [ferrite][1N5817][2200µF]
   ▼      ▼      ▼     ▼    ▼            │
 [IR×2][HC595][LCD][LED×4][USB cam×3]    ▼
                                  Servo SG90 ×2
                              
   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                  GND chung (1 bus)
   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

### 5.3 Mạch protection cho servo (bắt buộc khi share Pi 5V)

3 linh kiện thêm (~$0.50):

| Linh kiện | Tác dụng | Giá |
|---|---|---|
| Tụ điện **2200 µF / 16V** | Buffer dòng đột biến khi servo move | ~$0.30 |
| Diode Schottky **1N5817** | Chặn back-EMF từ servo trở về Pi rail | ~$0.10 |
| Ferrite bead (6Ω @ 100MHz) | Giảm nhiễu PWM motor — optional | ~$0.20 |

Sơ đồ:

```
Pi BOARD 4 (5V) ──[ferrite]──[1N5817 ►]───┬───► Servo VCC (đỏ)
                                          │
                                  [2200µF/16V]
                                          │
Pi BOARD 6 (GND) ─────────────────────────┴───► Servo GND (nâu)
```

**Lắp đặt**:
- Tụ 2200µF có cực: chân **dài (+)** phía 5V, chân **ngắn (−)** phía GND
- Diode 1N5817: vạch trắng/bạc = catot, hướng vạch về phía servo (anode về Pi)
- Đặt tụ + diode **càng gần servo càng tốt** (≤10cm)

### 5.4 Kiến trúc 2 PSU — bắt buộc khi dùng MG996R

```
       PSU 1: USB-C 5V/5A           PSU 2: 5-6V/3A barrel
       (Pi5 chính hãng)              (servo riêng, 27W+)
              │                             │
              ▼                             ▼
            Pi 5                       Servo MG996R ×2
              │                             │
       ━━━━━━━┷━━━━━━━━━━━━━━━━━━━━━━━━━━━━┷━━━━━━━
                       GND chung (BẮT BUỘC)
       ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

⚠️ **Lý do bắt buộc nguồn ngoài cho MG996R**:
- Stall current 2.5 A × 2 servo = 5 A peak transient
- Vượt budget Pi 5V rail (~2 A dư)
- Pi sẽ detect under-voltage → throttle CPU → service lag, frame drop
- GND của nguồn ngoài **PHẢI nối chung** GND Pi để tín hiệu PWM hoạt động

### 5.5 Acceptance test sau khi đi nguồn xong

```bash
# Trên Pi5
vcgencmd get_throttled
```

| Output | Kết luận |
|---|---|
| `throttled=0x0` | ✅ Nguồn OK |
| `throttled=0x50000` | ⚠️ Under-voltage hiện tại → cần tăng tụ hoặc đổi PSU |
| `throttled=0x50005` | ⚠️ Đã từng under-voltage → nguồn không ổn |

Test stress 2 servo song song:
```bash
curl -X POST http://localhost:5000/api/gates/gate_in/open &
curl -X POST http://localhost:5000/api/gates/gate_out/open &
wait
sleep 2
vcgencmd get_throttled  # phải vẫn 0x0
```

## 6. Test sau khi đấu nối

```bash
# Test 2 cụm cổng (servo + IR + LED)
python3 tools/test_gate_cluster_hardware.py

# Test LED 7-seg daisy chain
python3 tools/test_hc595_hardware.py

# Test LCD (nếu có)
python3 tools/test_lcd_hardware.py

# Test camera (sau khi setup.sh --udev)
ls -l /dev/cam_*
v4l2-ctl --list-devices
```

Khi tất cả PASS → chạy hệ thống:
```bash
python3 main.py                  # foreground
# hoặc
sudo systemctl start parking_lot # background daemon
```

Web dashboard: http://&lt;pi5-ip&gt;:5000

## 7. Khắc phục sự cố

| Vấn đề | Khả năng | Cách fix |
|---|---|---|
| Servo giật/không quay | Nguồn yếu | Cấp nguồn ngoài, kiểm tra GND chung |
| Servo kêu rè | Frequency sai | Pi PWM0/PWM1 chỉ khả dụng trên BCM 12, 13, 18, 19 |
| IR luôn báo có vật | Sai cực OUT, hoặc trimmer | Xoay biến trở trên FC-51, hoặc đảo `ir_invert` trong config |
| LED không sáng | Đảo cực, thiếu R, sai chân | Đổi cực, kiểm tra chân anode (chân dài) |
| 74HC595 hiện random | Sai DATA/CLK/LOAD, hoặc reverse | Đổi `reverse_order: true` trong config |
| LCD không hiện | I2C chưa bật, sai địa chỉ | `sudo i2cdetect -y 1`, đổi `address` trong config |
| Camera không nhận | Driver UVC, cổng USB hỏng | `dmesg \| tail`, thử cổng khác, `sudo bash setup.sh --udev` |
| Web banner đỏ "Recognizer khong san sang" | Thiếu yolov5/torch trong system Python | `bash setup.sh` (phase yolov5) |

---

Tham khảo thêm:
- `architecture.md` — kiến trúc tổng thể, luồng event
- `CLAUDE.md` — chỉ dẫn ngắn cho dev/AI agent
- `config/config.yaml` — đổi pin nếu cần (KHÔNG sửa code)
- `setup.sh` — cài tất cả deps + udev + systemd trong 1 file
