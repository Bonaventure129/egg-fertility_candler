import RPi.GPIO as GPIO
import time

# Pin definitions (from previous step)
IN1 = 17
IN2 = 18
IN3 = 27
IN4 = 22

# Setup
GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)
motor_pins = [IN1, IN2, IN3, IN4]
for pin in motor_pins:
    GPIO.setup(pin, GPIO.OUT)
    GPIO.output(pin, 0)

# 8-step sequence for 28BYJ-48 (Half-stepping for smoother torque)
step_sequence = [
    [1,0,0,0],
    [1,1,0,0],
    [0,1,0,0],
    [0,1,1,0],
    [0,0,1,0],
    [0,0,1,1],
    [0,0,0,1],
    [1,0,0,1]
]

def move_motor(steps, delay=0.001):
    direction = 1 if steps > 0 else -1
    steps = abs(steps)
    step_counter = 0
    
    for _ in range(steps):
        for pin in range(4):
            GPIO.output(motor_pins[pin], step_sequence[step_counter][pin])
        
        step_counter += direction
        
        # Wrap sequence counter
        if step_counter >= len(step_sequence):
            step_counter = 0
        elif step_counter < 0:
            step_counter = len(step_sequence) - 1
            
        time.sleep(delay)
        
    # Turn off pins to prevent motor heating while idle
    for pin in motor_pins:
        GPIO.output(pin, 0)

try:
    print("Stepper Calibration Tool Started.")
    print("The 28BYJ-48 requires approx 4096 steps for ONE full 360-degree rotation.")
    print("Make sure the mechanism is currently at your EXACT 'Closed' starting position.\n")
    
    absolute_position = 0
    
    while True:
        user_input = input("Enter steps (+ to open, - to close) or 'q' to quit: ")
        
        if user_input.lower() == 'q':
            break
            
        try:
            steps_to_move = int(user_input)
            print(f"Moving {steps_to_move} steps...")
            
            start_time = time.time()
            move_motor(steps_to_move)
            end_time = time.time()
            
            absolute_position += steps_to_move
            time_taken = round(end_time - start_time, 2)
            
            print(f"Done in {time_taken} seconds.")
            print(f"CURRENT ABSOLUTE POSITION: {absolute_position} steps\n")
            
        except ValueError:
            print("Invalid input. Please enter a number or 'q'.")

except KeyboardInterrupt:
    print("\nCalibration interrupted.")
finally:
    GPIO.cleanup()
    print("GPIO Cleaned up. Final Position noted:", absolute_position)
