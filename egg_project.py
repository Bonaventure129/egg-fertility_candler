import RPi.GPIO as GPIO
import time
import subprocess
import os
import numpy as np
import csv
import threading
from datetime import datetime
from luma.core.interface.serial import i2c
from luma.oled.device import sh1106
from PIL import Image, ImageDraw, ImageFont
import tensorflow.lite as tflite
from flask import Flask, render_template_string, jsonify, send_file

# --- CONFIGURATION ---
OPEN_STEPS = -6600
CLOSE_STEPS = 10250
PHOTO_DIR = "/home/conrad/egg_photos"
MODEL_PATH = "/home/conrad/egg_fertility_dir/egg_classifier.tflite"
LABELS_PATH = "/home/conrad/egg_fertility_dir/labels.txt"
CSV_LOG_PATH = "/home/conrad/egg_fertility_dir/research_data.csv"

os.makedirs(PHOTO_DIR, exist_ok=True)

# --- GLOBAL WEB STATE ---
web_state = {
    "status": "System Booting...",
    "verdict": "-",
    "confidence": "-",
    "last_image": None
}

# --- FLASK WEB SERVER SETUP ---
app = Flask(__name__)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Egg Fertility Monitor</title>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; text-align: center; background: #121212; color: #ffffff; padding: 20px; }
        .card { background: #1e1e1e; padding: 30px; border-radius: 12px; display: inline-block; box-shadow: 0 4px 8px rgba(0,0,0,0.5); min-width: 350px; }
        h1 { color: #4CAF50; }
        img { max-width: 300px; border: 3px solid #333; border-radius: 8px; margin-top: 20px; background: #000; min-height: 300px; }
        .status-badge { background: #333; padding: 8px 16px; border-radius: 20px; font-size: 14px; text-transform: uppercase; letter-spacing: 1px; }
    </style>
    <script>
        function updateDashboard() {
            fetch('/status')
                .then(response => response.json())
                .then(data => {
                    document.getElementById('sys_status').innerText = data.status;
                    document.getElementById('verdict').innerText = data.verdict + ' (' + data.confidence + '%)';
                    if(data.last_image && document.getElementById('egg_img').dataset.last != data.last_image) {
                        document.getElementById('egg_img').src = '/image?' + new Date().getTime();
                        document.getElementById('egg_img').dataset.last = data.last_image;
                    }
                });
        }
        setInterval(updateDashboard, 1000);
    </script>
</head>
<body onload="updateDashboard()">
    <h2>Live Egg Diagnostics</h2>
    <div class="card">
        <div class="status-badge" id="sys_status">Loading...</div>
        <h1 id="verdict">-</h1>
        <img id="egg_img" data-last="" src="" alt="Waiting for scan...">
    </div>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/status')
def status():
    return jsonify(web_state)

@app.route('/image')
def serve_image():
    if web_state["last_image"] and os.path.exists(web_state["last_image"]):
        return send_file(web_state["last_image"], mimetype='image/jpeg')
    return "No image", 404

def run_flask():
    # Disable debug/reloader to prevent interfering with hardware threads
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)

# --- START WEB SERVER IN BACKGROUND ---
flask_thread = threading.Thread(target=run_flask)
flask_thread.daemon = True
flask_thread.start()

# --- LOAD AI MODEL ---
try:
    with open(LABELS_PATH, 'r') as f:
        labels = [line.strip() for line in f.readlines()]
except FileNotFoundError:
    labels = ["empty", "infertile", "spoiled"]

interpreter = tflite.Interpreter(model_path=MODEL_PATH)
interpreter.allocate_tensors()
input_details = interpreter.get_input_details()
output_details = interpreter.get_output_details()

# --- PIN DEFINITIONS ---
BTN_OPEN_CLOSE = 23
BTN_PROCESS = 24
RELAY_PIN = 25
MOTOR_PINS = [17, 18, 27, 22]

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
    web_state["status"] = status_text.replace('\n', ' ')
    
    image = Image.new("1", (display.width, display.height), 0)
    draw = ImageDraw.Draw(image)
    
    draw.rectangle((0, 0, display.width-1, 18), outline=255, fill=255)
    draw.text((4, 0), "Egg Fertility", font=font_large, fill=0)
    draw.text((4, 24), "Status:", font=font_small, fill=255)
    
    lines = status_text.split('\n')
    y_offset = 40
    for line in lines:
        draw.text((4, y_offset), line, font=font_large, fill=255)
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

def predict_image(image_path):
    print("\n" + "="*30)
    print("      DEBUGGING DIAGNOSTICS      ")
    print("="*30)
    
    img = Image.open(image_path).convert('RGB')
    width, height = img.size
    
    left = (width - 400) / 2
    top = (height - 600) / 2  
    right = (width + 400) / 2
    bottom = top + 400 
    
    img = img.crop((left, top, right, bottom))
    cropped_path = image_path.replace(".jpg", "_cropped.jpg")
    img.save(cropped_path)
    
    # Update web dashboard with the new image
    web_state["last_image"] = cropped_path
    
    img_array = np.array(img, dtype=np.float32)
    avg_brightness = np.mean(img_array)
    
    img = img.resize((224, 224))
    img_array = np.array(img, dtype=np.float32)
    input_data = np.expand_dims(img_array, axis=0)

    interpreter.set_tensor(input_details[0]['index'], input_data)
    interpreter.invoke()
    output_data = interpreter.get_tensor(output_details[0]['index'])
    
    predicted_idx = np.argmax(output_data[0])
    confidence = output_data[0][predicted_idx] * 100
    
    verdict_text = labels[predicted_idx].upper()
    
    # Update web dashboard with AI results
    web_state["verdict"] = verdict_text
    web_state["confidence"] = f"{confidence:.1f}"
    
    try:
        file_exists = os.path.isfile(CSV_LOG_PATH)
        with open(CSV_LOG_PATH, mode='a', newline='') as csv_file:
            writer = csv.writer(csv_file)
            if not file_exists:
                writer.writerow(["Timestamp", "Image_File", "Avg_Brightness", "Empty_Prob", "Infertile_Prob", "Spoiled_Prob", "Final_Verdict", "Confidence"])
                
            timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            writer.writerow([
                timestamp_str, os.path.basename(image_path), f"{avg_brightness:.2f}",
                f"{output_data[0][0] * 100:.2f}", f"{output_data[0][1] * 100:.2f}",
                f"{output_data[0][2] * 100:.2f}", verdict_text, f"{confidence:.1f}"
            ])
            csv_file.flush()
            os.fsync(csv_file.fileno())
    except Exception as log_err:
        print(f">>> ERROR: Could not write to CSV! Reason: {log_err}\n")
    
    return verdict_text, confidence

def trigger_process():
    global system_busy
    system_busy = True
    
    web_state["verdict"] = "Analyzing..."
    web_state["confidence"] = "-"
    update_display("Capturing...")
    GPIO.output(RELAY_PIN, GPIO.HIGH) 
    time.sleep(2) 
    
    timestamp = datetime.now().strftime("%H%M%S")
    filename = os.path.join(PHOTO_DIR, f"egg_{timestamp}.jpg")
    
    cmd = f"rpicam-still -t 2000 -o {filename}"
    subprocess.run(cmd, shell=True)
    GPIO.output(RELAY_PIN, GPIO.LOW) 
    
    update_display("Analyzing...")
    try:
        result, confidence = predict_image(filename)
        update_display(f"{result}\n{confidence:.1f}%")
        time.sleep(5) 
    except Exception as e:
        update_display("AI Error")
        time.sleep(3)
    
    update_display("Tray Open\nReady" if is_open else "Tray Closed")
    system_busy = False

# --- MAIN LOOP ---
try:
    update_display("System Ready:\nTray Closed")
    last_btn1_state = GPIO.input(BTN_OPEN_CLOSE)
    last_btn2_state = GPIO.input(BTN_PROCESS)
    
    while True:
        btn1_state = GPIO.input(BTN_OPEN_CLOSE)
        btn2_state = GPIO.input(BTN_PROCESS)
        
        if btn2_state == 0 and last_btn2_state == 1 and not system_busy:
            trigger_process()
            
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
