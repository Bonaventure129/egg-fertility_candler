import RPi.GPIO as GPIO
import time
import subprocess
import os
import argparse
from datetime import datetime
from luma.core.interface.serial import i2c
from luma.oled.device import sh1106
from PIL import Image, ImageDraw, ImageFont

# --- COMMAND LINE ARGUMENTS ---
parser = argparse.ArgumentParser(description="Automated Egg Dataset Collection")
parser.add_argument('--label', type=str, required=True, choices=['infertile', 'spoiled', 'empty'], help="Label for the current batch")
args = parser.parse_args()

# --- CONFIGURATION ---
OPEN_STEPS = -6600
CLOSE_STEPS = 10250
DATASET_DIR = f"/home/conrad/new_egg_dataset/{args.label}"
os.makedirs(DATASET_DIR, exist_ok=True)

# --- PIN DEFINITIONS ---
BTN_OPEN_CLOSE = 23
BTN_PROCESS = 24
RELAY_PIN = 25
MOTOR_PINS = [17, 18, 27, 22]

# --- SYSTEM STATE ---
is_open = False
system_busy = False

# --- SETUP HARDWARE ---
GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)
GPIO.setup(BTN_OPEN_CLOSE, GPIO.IN)
GPIO.setup(BTN_PROCESS, GPIO.IN)
GPIO.setup(RELAY_PIN, GPIO.OUT)
GPIO.output(RELAY_PIN, GPIO.LOW) 

for pin in MOTOR_PINS:
    GPIO.setup(pin, GPIO.OUT)
    GPIO.output(pin, 0)

serial = i2c(port=1, address=0x3C)
display = sh1106(serial, width=128, height=64, rotate=0)
display.clear()

try:
    font_large = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
except IOError:
    font_large = ImageFont.load_default()
    font_small = ImageFont.load_default()

step_sequence = [[1,0,0,0], [1,1,0,0], [0,1,0,0], [0,1,1,0], [0,0,1,0], [0,0,1,1], [0,0,0,1], [1,0,0,1]]

# --- FUNCTIONS ---
def update_display(status_text):
    image = Image.new("1", (display.width, display.height), 0)
    draw = ImageDraw.Draw(image)
    
    draw.rectangle((0, 0, display.width-1, 14), outline=255, fill=255)
    draw.text((2, 0), f"Mode: {args.label.upper()}", font=font_small, fill=0)
    
    lines = status_text.split('\n')
    y_offset = 24
    for line in lines:
        draw.text((2, y_offset), line, font=font_large, fill=255)
        y_offset += 16
        
    display.display(image)

def move_stepper(steps):
    direction = 1 if steps > 0 else -1
    steps_left = abs(steps)
    step_counter = 0
    for _ in range(steps_left):
        for pin in range(4):
            GPIO.output(MOTOR_PINS[pin], step_sequence[step_counter][pin])
        step_counter += direction
        if step_counter >= len(step_sequence): step_counter = 0
        elif step_counter < 0: step_counter = len(step_sequence) - 1
        time.sleep(0.001)
    for pin in MOTOR_PINS: GPIO.output(pin, 0)

def auto_capture_100():
    global system_busy
    system_busy = True
    
    GPIO.output(RELAY_PIN, GPIO.HIGH) 
    update_display("Adjusting\nCamera...")
    time.sleep(2) # Let camera auto-exposure settle
    
    for i in range(1, 101):
        update_display(f"Capturing...\n{i} / 100")
        
        timestamp = datetime.now().strftime("%H%M%S")
        raw_filename = "/tmp/temp_egg.jpg"
        final_filename = os.path.join(DATASET_DIR, f"{args.label}_{timestamp}_{i}.jpg")
        
        # Take the raw photo
        cmd = f"rpicam-still -t 500 -o {raw_filename}"
        subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        # Apply the exact aggressive crop from your main script
        try:
            img = Image.open(raw_filename)
            width, height = img.size
            left = (width - 400) / 2
            top = (height - 600) / 2  
            right = (width + 400) / 2
            bottom = top + 400 
            
            img = img.crop((left, top, right, bottom))
            img = img.resize((224, 224)) # Resize it to save space on SD card
            img.save(final_filename)
        except Exception as e:
            print(f"Failed to process image {i}: {e}")
            
        # Short pause so you have time to slightly rotate the egg
        time.sleep(1)
        
    GPIO.output(RELAY_PIN, GPIO.LOW) 
    update_display("Done!\nSaved 100")
    time.sleep(3)
    update_display("Tray Open\nReady" if is_open else "Tray Closed\nReady")
    system_busy = False

# --- MAIN LOOP ---
try:
    update_display("Press Process\nto start 100")
    last_btn1_state = GPIO.input(BTN_OPEN_CLOSE)
    last_btn2_state = GPIO.input(BTN_PROCESS)
    
    while True:
        btn1_state = GPIO.input(BTN_OPEN_CLOSE)
        btn2_state = GPIO.input(BTN_PROCESS)
        
        # START AUTOMATIC COLLECTION
        if btn2_state == 0 and last_btn2_state == 1 and not system_busy:
            auto_capture_100()
            
        # OPEN/CLOSE/RESET BUTTON
        if btn1_state == 0 and last_btn1_state == 1:
            press_start_time = time.time()
            long_press_triggered = False
            
            while GPIO.input(BTN_OPEN_CLOSE) == 0:
                if time.time() - press_start_time > 3.0: 
                    update_display("Resetting\nHome...")
                    is_open = False
                    long_press_triggered = True
                    time.sleep(2)
                    update_display("Press Process\nto start 100")
                    break 
                time.sleep(0.1) 
            
            if not long_press_triggered and not system_busy:
                system_busy = True
                if not is_open:
                    move_stepper(OPEN_STEPS)
                    is_open = True
                else:
                    move_stepper(CLOSE_STEPS)
                    is_open = False
                update_display("Press Process\nto start 100")
                system_busy = False
        
        last_btn1_state = btn1_state
        last_btn2_state = btn2_state
        time.sleep(0.01) 

except KeyboardInterrupt:
    pass
finally:
    display.clear()
    GPIO.cleanup()
