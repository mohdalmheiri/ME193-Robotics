// Desk Pet sketch: the LED matrix + the MPU-6050, for board_app/python/main.py.
//
// This is HW6's Gait Recorder sketch, unchanged below this header
// (HW6 - Gait Identifier/unoq_app/sketch/sketch.ino):
//   draw_frame(String bits)  draws 104 '0'/'1' characters on the 8 x 13 matrix
//                            (the frame format of HW4's mqtt-led-matrix app)
//   get_batch()              returns every MPU-6050 reading since the last call,
//                            [counter, ax, ay, az, gx, gy, gz, ...] in g and deg/s,
//                            read at 100 Hz with +/-16 g and +/-2000 deg/s ranges
// Both are registered with Bridge.provide_safe, so Python uses Bridge.call.
//
// ADDED for the wheels (2026-12-02; written before the hardware, tested on board day):
//   motors(int left, int right)  wheel power -255..255 (negative = backwards) on the
//                                Cytron Maker Drive, one channel per wheel, driven
//                                "sign-magnitude" (one PWM pin + one direction pin):
//                                  left  wheel = M1A <- D10 (PWM), M1B <- D12 (direction)
//                                  right wheel = M2A <- D11 (PWM), M2B <- D13 (direction)
//                                (pins chosen for the 3D-printed chassis, 2026-12-03, so
//                                no wires sit above the LED matrix; ~10 and ~11 are PWM)
//   WATCHDOG: if no motors() call arrives for WATCHDOG_MS, loop() stops both wheels
//             by itself: if Python, the Bridge or Linux dies mid-drive, the pet stops.
//   light()                      the photoresistor on A0 (analogRead)

#include "Arduino_LED_Matrix.h"
#include "Arduino_RouterBridge.h"
#include <Wire.h>
#include <vector>

const int MATRIX_ROWS = 8;
const int MATRIX_COLS = 13;
Arduino_LED_Matrix matrix;
uint8_t frame[MATRIX_ROWS * MATRIX_COLS];

// ---- Wheels (Cytron Maker Drive, sign-magnitude) and the watchdog ----
// Maker Drive truth table, per channel (A = M1A/M2A, B = M1B/M2B):
//   A LOW,  B LOW   -> brake          A HIGH, B LOW   -> forward
//   A LOW,  B HIGH  -> backward       A HIGH, B HIGH  -> brake
// The PWM goes into A and the direction into B. With B LOW, the "on" part of
// each PWM pulse drives forward, so duty = speed. With B HIGH, the "on" part
// is a BRAKE (HIGH/HIGH) and only the "off" part drives backward, so the duty
// must be inverted: duty = 255 - speed. Careful: with B HIGH, duty 0 means
// FULL SPEED BACKWARDS, so a stop must always set B LOW and duty 0 together.
const int LEFT_PWM = 10;   // Maker Drive M1A
const int LEFT_DIR = 12;   // Maker Drive M1B
const int RIGHT_PWM = 11;  // Maker Drive M2A
const int RIGHT_DIR = 13;  // Maker Drive M2B
const unsigned long WATCHDOG_MS = 300;   // Python refreshes every 50 ms; silence this long = stop
unsigned long lastMotorCmd = 0;          // millis() of the last motors() call
bool moving = false;                     // any wheel powered right now

// ---- Light sensor ----
const int LIGHT_PIN = A0;  // photoresistor + resistor as a voltage divider

const uint8_t MPU_ADDR = 0x68;
TwoWire *mpuWire = &Wire;

const unsigned long SAMPLE_INTERVAL_MS = 10; // 100 Hz
unsigned long lastSampleMillis = 0;
uint32_t sampleCounter = 0;

// Samples are queued here as a flat list of floats:
// [counter, ax, ay, az, gx, gy, gz,  counter, ax, ay, az, gx, gy, gz,  ...]
// Python pulls (and clears) this with Bridge.call("get_batch") a few times a
// second, so individual Bridge.notify() calls are never made at 100 Hz.
std::vector<float> sampleBuffer;
const size_t FIELDS_PER_SAMPLE = 7;
const size_t MAX_BUFFERED_SAMPLES = 2000; // ~20s backlog cap if Python ever stalls

bool probe(TwoWire &wire) {
  wire.begin();
  wire.beginTransmission(MPU_ADDR);
  return wire.endTransmission() == 0;
}

void writeReg(uint8_t reg, uint8_t val) {
  mpuWire->beginTransmission(MPU_ADDR);
  mpuWire->write(reg);
  mpuWire->write(val);
  mpuWire->endTransmission();
}

int16_t readWord(uint8_t reg) {
  mpuWire->beginTransmission(MPU_ADDR);
  mpuWire->write(reg);
  mpuWire->endTransmission(false);
  mpuWire->requestFrom((uint8_t)MPU_ADDR, (uint8_t)2);
  int16_t hi = mpuWire->read();
  int16_t lo = mpuWire->read();
  return (int16_t)((hi << 8) | lo);
}

// Exposed to Python: returns every sample collected since the last call, then empties the buffer.
std::vector<float> get_batch() {
  std::vector<float> out = sampleBuffer;
  sampleBuffer.clear();
  return out;
}

// Exposed to Python: draws Model 2's live guess. bits is a string of '0'/'1',
// one per pixel, row-major (row * MATRIX_COLS + col).
void draw_frame(String bits) {
  int count = MATRIX_ROWS * MATRIX_COLS;
  for (int i = 0; i < count; i++) {
    frame[i] = (i < bits.length() && bits.charAt(i) == '1') ? 7 : 0;
  }
  matrix.draw(frame);
}

// One wheel, sign-magnitude: power -255..255 (negative = backwards).
void setWheel(int pwmPin, int dirPin, int power) {
  power = constrain(power, -255, 255);
  if (power >= 0) {
    digitalWrite(dirPin, LOW);        // forward (and stop, at power 0: LOW/LOW = brake)
    analogWrite(pwmPin, power);       // duty = speed
  } else {
    digitalWrite(dirPin, HIGH);       // backward
    analogWrite(pwmPin, 255 + power); // inverted duty: 255 - speed (power is negative)
  }
}

void stopWheels() {
  // Direction LOW and duty 0 on both wheels: LOW/LOW = brake.
  setWheel(LEFT_PWM, LEFT_DIR, 0);
  setWheel(RIGHT_PWM, RIGHT_DIR, 0);
  moving = false;
}

// Exposed to Python: set both wheels. Every call also resets the watchdog.
void motors(int left, int right) {
  lastMotorCmd = millis();
  setWheel(LEFT_PWM, LEFT_DIR, left);
  setWheel(RIGHT_PWM, RIGHT_DIR, right);
  moving = (left != 0 || right != 0);
}

// Exposed to Python: the light level, 0 (dark) .. 1023 (bright).
int light() {
  return analogRead(LIGHT_PIN);
}

void setup() {
  pinMode(LEFT_PWM, OUTPUT);
  pinMode(LEFT_DIR, OUTPUT);
  pinMode(RIGHT_PWM, OUTPUT);
  pinMode(RIGHT_DIR, OUTPUT);
  stopWheels();                // wheels off from the very start

  matrix.begin();
  matrix.clear();

  Bridge.begin();
  // provide_safe (not provide) runs these between loop() calls. With plain
  // provide they run on the Bridge's own thread, so get_batch could copy the
  // buffer while loop() was halfway through pushing a sample's 7 values,
  // handing Python a partial sample (that crashed the app once).
  Bridge.provide_safe("get_batch", get_batch);
  Bridge.provide_safe("draw_frame", draw_frame);
  Bridge.provide_safe("motors", motors);
  Bridge.provide_safe("light", light);
  delay(500);

  bool onWire = probe(Wire);
  delay(50);
  bool onWire1 = probe(Wire1);
  if (onWire) {
    mpuWire = &Wire;
  } else if (onWire1) {
    mpuWire = &Wire1;
  }

  writeReg(0x6B, 0x00); // PWR_MGMT_1: wake up
  writeReg(0x1C, 0x18); // ACCEL_CONFIG: AFS_SEL=3 -> +/-16g
  writeReg(0x1B, 0x18); // GYRO_CONFIG: FS_SEL=3 -> +/-2000 deg/s

  sampleBuffer.reserve(FIELDS_PER_SAMPLE * 50);
}

void loop() {
  unsigned long now = millis();
  // The watchdog runs on every pass, before anything else: no motor command
  // for WATCHDOG_MS while a wheel is powered -> stop both wheels.
  if (moving && now - lastMotorCmd > WATCHDOG_MS) {
    stopWheels();
  }
  if (now - lastSampleMillis < SAMPLE_INTERVAL_MS) {
    return;
  }
  lastSampleMillis = now;

  int16_t ax = readWord(0x3B);
  int16_t ay = readWord(0x3D);
  int16_t az = readWord(0x3F);
  int16_t gx = readWord(0x43);
  int16_t gy = readWord(0x45);
  int16_t gz = readWord(0x47);

  // +/-16g -> 2048 LSB/g, +/-2000 deg/s -> 16.4 LSB/(deg/s)
  float axg = ax / 2048.0;
  float ayg = ay / 2048.0;
  float azg = az / 2048.0;
  float gxd = gx / 16.4;
  float gyd = gy / 16.4;
  float gzd = gz / 16.4;

  if (sampleBuffer.size() >= MAX_BUFFERED_SAMPLES * FIELDS_PER_SAMPLE) {
    // Python isn't keeping up: drop the oldest sample to bound memory use.
    // The counter gap this leaves behind is exactly what lets Python detect it.
    sampleBuffer.erase(sampleBuffer.begin(), sampleBuffer.begin() + FIELDS_PER_SAMPLE);
  }

  sampleBuffer.push_back((float)sampleCounter);
  sampleBuffer.push_back(axg);
  sampleBuffer.push_back(ayg);
  sampleBuffer.push_back(azg);
  sampleBuffer.push_back(gxd);
  sampleBuffer.push_back(gyd);
  sampleBuffer.push_back(gzd);
  sampleCounter++;
}
