import tensorflow as tf
from tensorflow.keras.preprocessing import image_dataset_from_directory
import os

# --- Configuration ---
DATA_DIR = "new_egg_dataset" # Ensure this matches your unzipped folder name
IMG_SIZE = (224, 224)
BATCH_SIZE = 16
EPOCHS = 15

print("Loading dataset...")
# Load Training Data
train_dataset = image_dataset_from_directory(
    DATA_DIR,
    validation_split=0.2,
    subset="training",
    seed=123,
    image_size=IMG_SIZE,
    batch_size=BATCH_SIZE
)

# Load Validation Data
val_dataset = image_dataset_from_directory(
    DATA_DIR,
    validation_split=0.2,
    subset="validation",
    seed=123,
    image_size=IMG_SIZE,
    batch_size=BATCH_SIZE
)

class_names = train_dataset.class_names
print(f"Classes detected: {class_names}")

# --- Data Augmentation ---
# Randomly flips and rotates images so the AI learns the egg's features, not its exact position
data_augmentation = tf.keras.Sequential([
    tf.keras.layers.RandomFlip('horizontal_and_vertical'),
    tf.keras.layers.RandomRotation(0.2),
])

# --- Build the Model ---
# Using MobileNetV2 for fast, low-RAM inference on the Raspberry Pi
preprocess_input = tf.keras.applications.mobilenet_v2.preprocess_input
base_model = tf.keras.applications.MobileNetV2(input_shape=IMG_SIZE + (3,), include_top=False, weights='imagenet')
base_model.trainable = False 

inputs = tf.keras.Input(shape=IMG_SIZE + (3,))
x = data_augmentation(inputs)
x = preprocess_input(x)
x = base_model(x, training=False)
x = tf.keras.layers.GlobalAveragePooling2D()(x)
x = tf.keras.layers.Dropout(0.2)(x) 
outputs = tf.keras.layers.Dense(len(class_names), activation='softmax')(x)
model = tf.keras.Model(inputs, outputs)

# --- Compile and Train ---
model.compile(optimizer='adam', loss='sparse_categorical_crossentropy', metrics=['accuracy'])

print("\nStarting Training...")
model.fit(train_dataset, validation_data=val_dataset, epochs=EPOCHS)

# --- Convert and Export to TFLite ---
print("\nConverting model to TFLite format for Raspberry Pi...")
converter = tf.lite.TFLiteConverter.from_keras_model(model)
tflite_model = converter.convert()

with open('egg_classifier.tflite', 'wb') as f:
    f.write(tflite_model)

with open('labels.txt', 'w') as f:
    f.write('\n'.join(class_names))

print("\nSuccess! Generated 'egg_classifier.tflite' and 'labels.txt'.")
