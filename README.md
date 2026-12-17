# Automated Egg Fertility Classification System (Edge AI)

![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%204-red)
![AI](https://img.shields.io/badge/Inference-TensorFlow%20Lite-orange)
![Web](https://img.shields.io/badge/Dashboard-Flask-green)

An autonomous, mechatronic edge-AI system built on the **Raspberry Pi 4 Model B** for non-destructive egg candling and fertility classification. Combining a motorized linear tray, controlled candling illumination, a quantized **MobileNetV2 TensorFlow Lite** model, an I2C OLED display, and a live **Flask** web dashboard, the system classifies eggs in real time into **Empty**, **Infertile**, or **Spoiled** while automatically logging empirical metrics to CSV for academic research and validation.

---

## Key Features

* **Edge AI Classification:** Runs a MobileNetV2 `.tflite` model locally on the Raspberry Pi CPU via the XNNPACK delegate with no internet connection required.
* **Automated Mechatronic Tray:** Uses a `28BYJ-48` stepper motor driven by a `ULN2003` driver board for smooth tray opening, closing, and homing.
* **Synchronized Candling Illumination:** Controls a high-intensity candling LED via a 5V relay module synchronized with the camera shutter.
* **Local Hardware UI:** Displays real-time operational status, classification verdicts, and confidence scores on a `0.96"` SH1106 I2C OLED display.
* **Live Web Monitoring Dashboard:** Runs a multi-threaded Flask web server on Port `5000`, streaming the latest cropped candling image, system status, and AI verdict to any browser on the local network.
* **Academic Data Logging:** Automatically appends timestamps, image filenames, average pixel brightness, class probabilities, and final predictions to `research_data.csv` with immediate disk flushing (`fsync`).
* **Autonomous Boot:** Configured as a `systemd` background service to launch automatically on power-up.

---

## System Architecture & Hardware Pinout

### Bill of Materials (BOM)
* Raspberry Pi 4 Model B
* Raspberry Pi Camera Module (OV5647, CSI Interface)
* `0.96"` I2C OLED Display (SH1106 driver, Address `0x3C`)
* `28BYJ-48` 5V Stepper Motor + `ULN2003` Driver Board
* 5V Single-Channel Relay Module + High-Intensity Candling LED
* 2× Tactile Push Buttons (Tray Control & Process Trigger)

### GPIO Pin Mapping (BCM Numbering)

| Component | Function | Raspberry Pi Pin (BCM) | Interface |
| :--- | :--- | :--- | :--- |
| **Tray Control Button** | Open / Close / 3s Home Reset | `GPIO 23` | Digital Input |
| **Process Button** | Trigger Capture & AI Inference | `GPIO 24` | Digital Input |
| **5V Relay Module** | Candling LED Power Control | `GPIO 25` | Digital Output |
| **ULN2003 IN1 – IN4** | Stepper Motor Phase Coils | `GPIO 17, 18, 27, 22` | Digital Output |
| **SH1106 OLED Display** | Local Status & Predictions | `GPIO 2 (SDA), GPIO 3 (SCL)` | I2C (`0x3C`) |
| **Pi Camera (OV5647)** | Candling Image Capture | Dedicated CSI Port | CSI |

---

## AI & Image Processing Pipeline

1. **Illumination & Capture:** The relay energizes the candling LED for 2 seconds to stabilize lighting, followed by `rpicam-still -t 2000` to allow the OV5647 sensor's auto-exposure to properly adapt to the dim red candling glow.
2. **Region of Interest (ROI) Cropping:** The raw `2592×1944` image is converted to 3-channel RGB and cropped to a `400×400` window centered on the egg holder, then resized to `224×224`.
3. **Inference:** Raw pixel values (`0–255`, `float32`) are passed directly into the TensorFlow Lite interpreter (preprocessing/normalization is embedded inside the MobileNetV2 model graph).
4. **Classification Output:** Returns confidence percentages across 3 classes (`EMPTY`, `INFERTILE`, `SPOILED`) and logs the results to disk.

---

## Project Structure

```text
egg_fertility_dir/
├── egg_project.py           # Main multi-threaded hardware, AI, & Flask application
├── egg_classifier.tflite    # Trained MobileNetV2 TensorFlow Lite model
├── labels.txt               # Class labels (empty, infertile, spoiled)
├── research_data.csv        # Auto-generated empirical log for research analysis
└── venv/                    # Python virtual environment
```

Captured raw and cropped images are stored in `/home/conrad/egg_photos/`.

---

## Installation & Setup

### 1. Enable Hardware Interfaces
Ensure I2C and the Camera interface are enabled on your Raspberry Pi:
```bash
sudo raspi-config
# Navigate to: Interface Options -> I2C -> Enable
```

### 2. Clone the Repository & Create Virtual Environment
```bash
git clone https://github.com/<your-username>/egg-fertility-classifier-rpi.git
cd egg-fertility-classifier-rpi

python3 -m venv venv
source venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install numpy pillow flask luma.oled RPi.GPIO tensorflow
```
*(Note: Depending on your Raspberry Pi OS and Python version, you may substitute `tensorflow` with `tflite-runtime` or `ai-edge-litert`.)*

### 4. Run Manually
```bash
python egg_project.py
```

---

## Running Automatically on Boot (`systemd`)

To run the system headlessly as an autonomous appliance on startup:

1. Create the service file:
   ```bash
   sudo nano /etc/systemd/system/egg_monitor.service
   ```

2. Add the following configuration (includes a 15-second delay to ensure the I2C bus and camera subsystem initialize cleanly):
   ```ini
   [Unit]
   Description=Egg Fertility Hardware and Web Monitor
   After=network.target

   [Service]
   User=conrad
   WorkingDirectory=/home/conrad/egg_fertility_dir
   ExecStartPre=/bin/sleep 15
   ExecStart=/home/conrad/egg_fertility_dir/venv/bin/python /home/conrad/egg_fertility_dir/egg_project.py
   Restart=always
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```

3. Enable and start the service:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable egg_monitor.service
   sudo systemctl start egg_monitor.service
   ```

4. Check service status or live logs:
   ```bash
   sudo systemctl status egg_monitor.service
   ```

---

## Usage

### Physical Controls
* **Short Press `BTN_OPEN_CLOSE` (GPIO 23):** Opens or closes the motorized egg tray.
* **Long Press `BTN_OPEN_CLOSE` (> 3 seconds):** Resets the tray's logical home state to *Closed*.
* **Press `BTN_PROCESS` (GPIO 24):** Activates the candling LED, captures an image, runs AI inference, displays the verdict on the OLED, updates the web dashboard, and logs the row to CSV.

### Live Web Dashboard
Open any browser connected to the same local network as the Raspberry Pi and navigate to:
```text
http://<RASPBERRY_PI_IP>:5000
```

### Exporting Research Data
Pull the empirical CSV log to your computer for confusion matrix generation and statistical analysis:
```bash
scp conrad@conradpi:/home/conrad/egg_fertility_dir/research_data.csv .
```

---

## Engineering & Calibration Notes

* **Avoiding Double-Normalization:** Because MobileNetV2's rescaling layer (`[-1, 1]`) is baked into the exported `.tflite` graph, the inference script intentionally passes raw `0–255` `float32` pixel arrays. Manually dividing by `127.5` during inference will compress pixel variance and freeze predictions.
* **Exposure Timing:** Using `-t 2000` in `rpicam-still` is critical for dark-chamber candling. Shorter timeouts (e.g., `500ms`) can underexpose red-glowing infertile eggs, causing them to resemble pitch-black spoiled eggs.

---

## License

This project is licensed under the MIT License. See the `LICENSE` file for details.