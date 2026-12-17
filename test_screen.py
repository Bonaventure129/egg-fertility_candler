from smbus2 import SMBus
from PIL import Image, ImageDraw
import time
import sys

BUS = 1
ADDR = 0x3C
CONTROLLER = "SH1106"          # change to "SSD1306" if the image looks wrong
COL_OFFSET = 2 if CONTROLLER == "SH1106" else 0

bus = SMBus(BUS)


def write(ctrl, payload, retries=5):
    """Write with retries. ctrl 0x00 = command, 0x40 = display data."""
    last = None
    for _ in range(retries):
        try:
            bus.write_i2c_block_data(ADDR, ctrl, payload)
            return
        except OSError as e:
            last = e
            time.sleep(0.05)
    raise last


def cmd(*bytes_):
    # One byte per transaction, like i2cset
    for b in bytes_:
        write(0x00, [b])
        time.sleep(0.002)


INIT = [
    ("display off",        (0xAE,)),
    ("clock divide",       (0xD5, 0x80)),
    ("multiplex 64",       (0xA8, 0x3F)),
    ("display offset",     (0xD3, 0x00)),
    ("start line",         (0x40,)),
    ("charge pump ON",     (0x8D, 0x14)),
    ("page addr mode",     (0x20, 0x02)),
    ("segment remap",      (0xA1,)),
    ("com scan reverse",   (0xC8,)),
    ("com pins",           (0xDA, 0x12)),
    ("contrast",           (0x81, 0xCF)),
    ("precharge",          (0xD9, 0xF1)),
    ("vcom detect",        (0xDB, 0x40)),
    ("resume from RAM",    (0xA4,)),
    ("normal (not invert)", (0xA6,)),
    ("display ON",         (0xAF,)),
]


def init_display():
    for name, c in INIT:
        try:
            cmd(*c)
            print(f"  ok   {name}")
        except OSError as e:
            print(f"  FAIL {name}: {e}")
            print("\nFailed at this step. If it is right after 'charge pump ON',")
            print("it is a power sag: move VCC to the 5V pin (pin 2/4), add a")
            print("10uF cap across VCC/GND, and check `vcgencmd get_throttled`.")
            sys.exit(1)
        if name == "charge pump ON":
            time.sleep(0.15)   # let the pump settle


def show(image):
    pix = image.convert("1").load()
    w, h = image.size
    for page in range(h // 8):
        cmd(0xB0 + page,
            0x00 + (COL_OFFSET & 0x0F),
            0x10 + (COL_OFFSET >> 4))
        row = []
        for x in range(w):
            byte = 0
            for bit in range(8):
                if pix[x, page * 8 + bit]:
                    byte |= 1 << bit
            row.append(byte)
        for i in range(0, len(row), 16):
            write(0x40, row[i:i + 16])


def clear():
    show(Image.new("1", (128, 64), 0))


print(f"Initializing {CONTROLLER} on bus {BUS}, address {hex(ADDR)}")
init_display()

# Step 1: all pixels on for 2 seconds (proves the panel itself works)
print("All pixels ON for 2 seconds...")
cmd(0xA5)
time.sleep(2)
cmd(0xA4)

# Step 2: draw the test image
clear()
img = Image.new("1", (128, 64), 0)
d = ImageDraw.Draw(img)
d.rectangle((0, 0, 127, 63), outline=255, fill=0)
d.text((15, 20), "Screen Test", fill=255)
d.text((15, 40), f"{CONTROLLER} Active", fill=255)
show(img)
print("Image sent. Press Ctrl+C to clear and exit.")

try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    clear()
    cmd(0xAE)
    bus.close()
    print("\nScreen cleared. Exiting.")