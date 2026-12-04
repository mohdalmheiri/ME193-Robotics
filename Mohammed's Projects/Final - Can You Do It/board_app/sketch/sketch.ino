// Desk Pet sketch: the LED matrix + the MPU-6050, for board_app/python/main.py.
//
// Based on HW6's Gait Recorder sketch (changes are listed below)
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
//   WATCHDOG: if no motors() call arrives for WATCHDOG_MS, the wheels stop by
//             themselves: if Python, the Bridge or Linux dies mid-drive, the pet stops.
//   light()                      the photoresistor on A0 (analogRead)
//
// CHANGED for safety (2026-12-03, after the microcontroller froze once on board night):
//   - The watchdog no longer depends on loop(). loop() also reads the MPU-6050, and
//     on this core a stuck I2C transfer only gives up after 500 ms (the firmware's
//     CONFIG_I2C_STM32_TRANSFER_TIMEOUT_MSEC; Wire has no setWireTimeout here), so
//     a dead sensor bus could have kept the wheels running for seconds. Now a
//     Zephyr timer fires every 20 ms and hands a short job to Zephyr's system work
//     queue (its own thread, higher priority than loop()); the job does the
//     watchdog check. The old check in loop() stays as a backup.
//   - A mutex (a lock) around every change to the wheel pins, so a watchdog stop can
//     never land halfway through a motors() update (direction HIGH + duty 0 would be
//     full speed backwards). The lock is never held while reading the sensor, and
//     the watchdog job only waits 5 ms for it (then tries again 20 ms later).
//   - The sensor is read in one burst of 14 bytes (2 I2C transfers instead of 12),
//     and a failed read is skipped instead of being sent as garbage.
//   - I2C bus recovery at boot: before Wire.begin(), 9 clock pulses on SCL (D21)
//     and a STOP. A flash resets the microcontroller, often in the middle of a
//     sensor read; the MPU-6050 keeps its power and can be left holding SDA (D20)
//     low, so the bus stays stuck and setup() never finishes (the app then fails
//     with "draw_frame timed out"). The pulses let the sensor finish its byte and
//     let go of SDA. Wire (I2C2) is SDA = D20 / PB11, SCL = D21 / PB10 (variant.h).
//   safety_stats()               [watchdog-job stops, loop() backup stops, failed sensor reads,
//                                 SDA was stuck low at boot (1/0), sensor bus (0 = Wire, 1 = Wire1, -1 none)]
//   test_freeze_loop(int ms)     TEST ONLY: blocks loop() for up to 2 s to prove the
//                                watchdog still stops the wheels. Off unless
//                                ENABLE_TEST_HOOKS is true; keep it false in the final build.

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
const int WATCHDOG_TICK_MS = 20;         // how often the watchdog job checks
// volatile: written by one thread (loop) and read by another (the watchdog job)
volatile unsigned long lastMotorCmd = 0; // millis() of the last motors() call
volatile bool moving = false;            // any wheel powered right now

// TEST ONLY: true adds test_freeze_loop(). MUST be false in the final build.
const bool ENABLE_TEST_HOOKS = false;

struct k_mutex wheelLock;                // only one thread changes the wheel pins at a time
struct k_timer watchdogTimer;            // fires every WATCHDOG_TICK_MS
struct k_work watchdogWork;              // the check itself, run by the system work queue
volatile uint32_t watchdogJobStops = 0;  // counters for safety_stats()
volatile uint32_t loopBackupStops = 0;
volatile uint32_t sensorReadErrors = 0;
int sdaStuckAtBoot = 0;                  // 1 if the bus recovery found SDA held low
int mpuBus = -1;                         // which bus answered the probe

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

// I2C lines are "open drain": a device pulls a line LOW, and a resistor pulls it
// back HIGH when everyone lets go. So here LOW = drive the pin low, and HIGH =
// let go (input with pull-up). Never drive HIGH: the sensor may be holding it low.
void letGo(int pin) { pinMode(pin, INPUT_PULLUP); }
void pullLow(int pin) { pinMode(pin, OUTPUT); digitalWrite(pin, LOW); }

// Frees a stuck I2C bus (before Wire.begin()): 9 clock pulses, so a sensor cut
// off mid-byte can finish it and release SDA, then a START + STOP so it is
// ready for a new transfer. Returns true if SDA was stuck low beforehand.
bool recoverI2CBus() {
  letGo(SDA);
  letGo(SCL);
  delayMicroseconds(10);
  bool stuck = (digitalRead(SDA) == LOW);
  for (int i = 0; i < 9; i++) {
    pullLow(SCL);
    delayMicroseconds(5);              // 5 us low + 5 us high = 100 kHz, standard I2C speed
    letGo(SCL);
    delayMicroseconds(5);
  }
  pullLow(SDA);                        // SDA falls while SCL is high: START
  delayMicroseconds(5);
  letGo(SDA);                          // SDA rises while SCL is high: STOP
  delayMicroseconds(5);
  return stuck;
}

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

// Reads registers 0x3B..0x48 in one burst: ax, ay, az, temperature, gx, gy, gz
// (2 bytes each, high byte first). Returns false if either I2C transfer failed,
// so a failed read is never turned into numbers. No lock is held here.
bool readSample(int16_t values[7]) {
  mpuWire->beginTransmission(MPU_ADDR);
  mpuWire->write(0x3B);                                   // start at ACCEL_XOUT_H
  if (mpuWire->endTransmission(false) != 0) {
    return false;                                         // 1 = the write failed
  }
  if (mpuWire->requestFrom((uint8_t)MPU_ADDR, (size_t)14) != 14) {
    return false;                                         // 0 = the read failed
  }
  for (int i = 0; i < 7; i++) {
    int16_t hi = mpuWire->read();
    int16_t lo = mpuWire->read();
    values[i] = (int16_t)((hi << 8) | lo);
  }
  return true;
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

// Both wheels off. The caller must hold wheelLock (or be in setup()).
void stopWheelsLocked() {
  // Direction LOW and duty 0 on both wheels: LOW/LOW = brake.
  setWheel(LEFT_PWM, LEFT_DIR, 0);
  setWheel(RIGHT_PWM, RIGHT_DIR, 0);
  moving = false;
}

// True if a wheel is powered and no motors() call came for WATCHDOG_MS.
bool watchdogExpired() {
  return moving && millis() - lastMotorCmd > WATCHDOG_MS;
}

// The watchdog job: runs on Zephyr's system work queue thread, not in loop(),
// so a stuck or slow loop() can't stop it.
void watchdogJob(struct k_work *work) {
  if (!watchdogExpired()) {
    return;
  }
  if (k_mutex_lock(&wheelLock, K_MSEC(5)) != 0) {
    return;                       // motors() is mid-update: check again in 20 ms
  }
  if (watchdogExpired()) {        // check again with the lock held
    stopWheelsLocked();
    watchdogJobStops++;
  }
  k_mutex_unlock(&wheelLock);
}

// The timer runs in an interrupt, where waiting for a lock isn't allowed,
// so it only hands the job to the work queue. (k_work_submit isn't exported to
// sketches on this core; submitting to k_sys_work_q is the same thing.)
void watchdogTick(struct k_timer *timer) {
  k_work_submit_to_queue(&k_sys_work_q, &watchdogWork);
}

// Exposed to Python: set both wheels. Every call also resets the watchdog.
void motors(int left, int right) {
  if (k_mutex_lock(&wheelLock, K_MSEC(50)) != 0) {
    return;                       // never happens in practice; the watchdog stays in charge
  }
  lastMotorCmd = millis();
  setWheel(LEFT_PWM, LEFT_DIR, left);
  setWheel(RIGHT_PWM, RIGHT_DIR, right);
  moving = (left != 0 || right != 0);
  k_mutex_unlock(&wheelLock);
}

// Exposed to Python: [watchdog-job stops, loop() backup stops, failed sensor reads]
std::vector<float> safety_stats() {
  return {(float)watchdogJobStops, (float)loopBackupStops, (float)sensorReadErrors,
          (float)sdaStuckAtBoot, (float)mpuBus};
}

// TEST ONLY (registered only if ENABLE_TEST_HOOKS): keeps loop() busy for ms
// milliseconds, at most 2000, like a stuck sensor read that never yields.
void test_freeze_loop(int ms) {
  unsigned long start = millis();
  unsigned long limit = constrain(ms, 0, 2000);
  while (millis() - start < limit) {
    // busy on purpose: loop() can't run, and neither can motors() (provide_safe)
  }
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
  k_mutex_init(&wheelLock);
  stopWheelsLocked();          // wheels off from the very start (nothing else runs yet)
  // The watchdog: a timer every WATCHDOG_TICK_MS that queues watchdogJob
  k_work_init(&watchdogWork, watchdogJob);
  k_timer_init(&watchdogTimer, watchdogTick, NULL);
  k_timer_start(&watchdogTimer, K_MSEC(WATCHDOG_TICK_MS), K_MSEC(WATCHDOG_TICK_MS));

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
  Bridge.provide_safe("safety_stats", safety_stats);
  if (ENABLE_TEST_HOOKS) {
    Bridge.provide_safe("test_freeze_loop", test_freeze_loop);
  }
  delay(500);

  sdaStuckAtBoot = recoverI2CBus() ? 1 : 0;   // before Wire.begin() (inside probe)
  bool onWire = probe(Wire);
  delay(50);
  bool onWire1 = probe(Wire1);
  if (onWire) {
    mpuWire = &Wire;
    mpuBus = 0;
  } else if (onWire1) {
    mpuWire = &Wire1;
    mpuBus = 1;
  }

  writeReg(0x6B, 0x00); // PWR_MGMT_1: wake up
  writeReg(0x1C, 0x18); // ACCEL_CONFIG: AFS_SEL=3 -> +/-16g
  writeReg(0x1B, 0x18); // GYRO_CONFIG: FS_SEL=3 -> +/-2000 deg/s

  sampleBuffer.reserve(FIELDS_PER_SAMPLE * 50);
}

void loop() {
  unsigned long now = millis();
  // Backup watchdog (the main one is watchdogJob): same check on every pass.
  // Only waits 5 ms for the lock, and never holds it during the sensor read.
  if (watchdogExpired() && k_mutex_lock(&wheelLock, K_MSEC(5)) == 0) {
    if (watchdogExpired()) {
      stopWheelsLocked();
      loopBackupStops++;
    }
    k_mutex_unlock(&wheelLock);
  }
  if (now - lastSampleMillis < SAMPLE_INTERVAL_MS) {
    return;
  }
  lastSampleMillis = now;

  int16_t v[7];                       // ax, ay, az, temperature, gx, gy, gz
  if (!readSample(v)) {
    sensorReadErrors++;
    sampleCounter++;                  // leave a gap in the counter, so Python can see it
    return;
  }
  int16_t ax = v[0], ay = v[1], az = v[2];
  int16_t gx = v[4], gy = v[5], gz = v[6];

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
