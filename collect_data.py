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
parser = argparse.ArgumentParser(description="Egg Dataset Collection")
parser.add_argument('--label', type=str, required=True, choices=['infertile', 'spoiled', 'empty'], help="Label for the current batch of images")
args = parser.parse_args()

# --- CONFIGURATION ---
OPEN_STEPS = -6600
CLOSE_STEPS = 10250
DATASET_DIR = f"/home/conrad/egg_dataset/{args.label}"
os.makedirs(DATASET_DIR, exist_ok=True)

# --- PIN DEFINITIONS ---
BTN_OPEN_CLOSE = 23
BTN_PROCESS = 24
RELAY_PIN = 25
MOTOR_PINS = [17, 18, 27, 22]

# --- SYSTEM STATE ---
is_open = False
system_busy = False
image_count = len(os.listdir(DATASET_DIR)) # Count existing images in folder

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
    
    draw.text((2, 18), f"Count: {image_count}", font=font_small, fill=255)
    
    lines = status_text.split('\n')
    y_offset = 34
    for line in lines:
        draw.text((2, y_offset), line, font=font_large, fill=255)
        y_offset += 14
        
    display.display(image)

def move_stepper(steps):
    direction = 1 if steps > 0 else -1
    steps_left = abs(steps)
    step_counter = 0
    
    for _ in range(steps_left):
        for pin in range(4):
            GPIO.output(MOTOR_PINS[pin], step_sequence[step_counter][pin])
        step_counter += direction
        if step_counter >= len(step_sequence):
            step_counter = 0
        elif step_counter < 0:
            step_counter = len(step_sequence) - 1
        time.sleep(0.001)
        
    for pin in MOTOR_PINS:
        GPIO.output(pin, 0)

def trigger_capture():
    global system_busy, image_count
    system_busy = True
    
    update_display("Capturing...")
    GPIO.output(RELAY_PIN, GPIO.HIGH) 
    time.sleep(2) # Auto-exposure wait
    
    timestamp = datetime.now().strftime("%H%M%S")
    filename = os.path.join(DATASET_DIR, f"{args.label}_{timestamp}.jpg")
    
    cmd = f"rpicam-still -t 1000 -o {filename}"
    subprocess.run(cmd, shell=True)
    
    GPIO.output(RELAY_PIN, GPIO.LOW) 
    image_count += 1
    
    update_display("Saved!\nReady.")
    time.sleep(1) 
    update_display("Tray Open" if is_open else "Tray Closed")
    system_busy = False

# --- MAIN LOOP ---
try:
    update_display("System Ready\nTray Closed")
    last_btn1_state = GPIO.input(BTN_OPEN_CLOSE)
    last_btn2_state = GPIO.input(BTN_PROCESS)
    
    while True:
        btn1_state = GPIO.input(BTN_OPEN_CLOSE)
        btn2_state = GPIO.input(BTN_PROCESS)
        
        # Capture Button
        if btn2_state == 0 and last_btn2_state == 1 and not system_busy:
            trigger_capture()
            
        # Open/Close/Reset Button
        if btn1_state == 0 and last_btn1_state == 1:
            press_start_time = time.time()
            long_press_triggered = False
            
            while GPIO.input(BTN_OPEN_CLOSE) == 0:
                if time.time() - press_start_time > 3.0: 
                    update_display("Resetting\nHome...")
                    is_open = False
                    long_press_triggered = True
                    time.sleep(2)
                    update_display("Tray Closed")
                    break 
                time.sleep(0.1) 
            
            if not long_press_triggered and not system_busy:
                system_busy = True
                if not is_open:
                    update_display("Opening Tray...")
                    move_stepper(OPEN_STEPS)
                    is_open = True
                    update_display("Tray Open")
                else:
                    update_display("Closing Tray...")
                    move_stepper(CLOSE_STEPS)
                    is_open = False
                    update_display("Tray Closed")
                system_busy = False
        
        last_btn1_state = btn1_state
        last_btn2_state = btn2_state
        time.sleep(0.01) 

except KeyboardInterrupt:
    pass
finally:
    display.clear()
    GPIO.cleanup()