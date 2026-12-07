# ME193-3: AI in Mobile Robots

Each folder here is one ME193-3 assignment: a robot (LEGO Education hubs or
an Arduino UNO Q car) controlled by AI running on the laptop, from pose
tracking and AprilTags to sound, YOLO object detection and behavior trees.
Every folder has its own README explaining what the robot does and how to
run it. They all follow the same sections: how it works, hardware, files,
setup and run, and tuning and notes, plus credits when some of the code
comes from someone else.

## Assignments

| Folder | Assignment | Summary |
|---|---|---|
| [`HW1 - Pose Race/`](./HW1%20-%20Pose%20Race) | Pose Race (HW1) | Control a LEGO car with arm gestures tracked via webcam + MediaPipe Pose |
| [`HW2 - AprilTag Parking/`](./HW2%20-%20AprilTag%20Parking) | AprilTag Parking (HW2) | Drive a LEGO car to center an AprilTag in a webcam (or phone-camera) feed using a P/spring controller |
| [`HW3 - The Whistling World Cup/`](./HW3%20-%20The%20Whistling%20World%20Cup) | The Whistling World Cup (HW3) | Drive a LEGO car with recorder notes and claps picked up by the laptop mic, playing ball vs. goalie over MQTT |
| [`HW4 - Door-to-door Service/`](./HW4%20-%20Door-to-door%20Service) | Door-to-door Service (HW4) | Detect LEGO minifigs with a YOLO model on the laptop camera and send their position over MQTT to an Arduino UNO Q car |
| [`MT1 - A Little Ping Pong/`](./MT1%20-%20A%20Little%20Ping%20Pong) | A Little Ping Pong (MT1) | Augmented-reality ping-pong against a virtual opponent: a LEGO Double Motor is the paddle (AprilTag + MediaPipe tracking, trained IMU swing classifier, haptics), with the live score over MQTT on an Arduino UNO Q scoreboard |
| [`HW5 - Sumo Wrestling/`](./HW5%20-%20Sumo%20Wrestling) | Sumo Wrestling (HW5) | LEGO sumo robot with shared control: a behavior tree fuses the controller levers with a color sensor (tape edge) and an HC-SR04 on an Arduino UNO Q over MQTT (opponent boost) |
| [`HW6 - Gait Identifier/`](./HW6%20-%20Gait%20Identifier) | Gait Identifier (HW6) | Wearable MPU-6050 on an Arduino UNO Q that tells standing, walking, running and biking apart live, with a threshold model and a decision tree trained on the laptop |
| [`HW7 - How Many Steps/`](./HW7%20-%20How%20Many%20Steps) | How many steps? (HW7) | Ankle-worn IMU on an Arduino UNO Q that counts steps and estimates distance live with a committee of small PyTorch nets trained on counted trials, shown on a live dashboard |
| [`MT2 - The Impenetrable Safe/`](./MT2%20-%20The%20Impenetrable%20Safe) | The Impenetrable Safe (MT2) | A box that unlocks when a PyTorch CNN counts the right 3-number finger code on a webcam, with an Arduino UNO Q swinging the latch through a Cytron Maker Drive |
| [`HW8 - Silly Walks Simulated/`](./HW8%20-%20Silly%20Walks%20Simulated) | Silly Walks Simulated (HW8) | A wheel-less LEGO Double Motor robot with brick legs, exported from Onshape to a MuJoCo model, checked against the real robot, then taught to walk straight with an MJLab policy (within 13° of straight in all 5 real-robot runs) |
| [`HW9 - Behavior Cloning Navigation/`](./HW9%20-%20Behavior%20Cloning%20Navigation) | Behavior Cloning Navigation (HW9) | A wearable that guides someone to Nolop without GPS: a step counter and the gyro of one ankle sensor on an Arduino UNO Q feed a behavior-cloned lookup-table policy, and the board serves the phone page for recording, navigating and corrections; trained on 7 route walks (demonstrations plus DAgger corrections) and tested on a final filmed walk |
| [`Final - Can You Do It/`](./Final%20-%20Can%20You%20Do%20It) | Can You Do It (Final) | A desk pet on wheels on an Arduino UNO Q: an LED-matrix face, an IMU and two motors, controlled in plain English over MQTT through a fixed skill whitelist fed by a small LLM running on the board (Qwen2.5-0.5B via llama.cpp, grammar-constrained, asks or refuses when unsure), compared with a no-AI keyword baseline |

## Setup

All the laptop-side code runs from one virtual environment at the root of
the repo. From the repo root:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r "Mohammed's Projects/requirements.txt"
```

That covers Pose Race, AprilTag Parking, The Whistling World Cup and A Little Ping Pong.
`pyaudio` (for The Whistling World Cup) also needs the PortAudio library;
see that project's README.

Door-to-door Service has its own requirements, since YOLO is a big install:

```
pip install -r "Mohammed's Projects/HW4 - Door-to-door Service/YOLO/requirements.txt"
```

Gait Identifier's training has its own requirements too:

```
pip install -r "Mohammed's Projects/HW6 - Gait Identifier/training/requirements.txt"
```

How Many Steps uses PyTorch for its neural net:

```
pip install -r "Mohammed's Projects/HW7 - How Many Steps/training/requirements.txt"
```

Silly Walks Simulated uses onshape-to-robot and MuJoCo (it also needs Onshape API keys in a `.env` file; see its README):

```
pip install -r "Mohammed's Projects/HW8 - Silly Walks Simulated/requirements.txt"
```

Behavior Cloning Navigation's training uses numpy and matplotlib:

```
pip install -r "Mohammed's Projects/HW9 - Behavior Cloning Navigation/training/requirements.txt"
```

Can You Do It (the final project) uses paho-mqtt over websockets and llama-cpp-python, which compiles during install (built CPU-only like the board; its model files are downloaded separately, see that README):

```
CMAKE_ARGS="-DGGML_METAL=OFF -DGGML_BLAS=OFF" pip install -r "Mohammed's Projects/Final - Can You Do It/requirements.txt"
```

The `ArduinoApps` in Door-to-door Service, the `unoq_scoreboard` app in A Little
Ping Pong and the `unoq_app` folders in Sumo Wrestling and Gait Identifier run on the
Arduino UNO Q, not the laptop; see their READMEs for deploying.

Some of the code here comes from classmates' repos. Those projects'
READMEs say which parts and link to the original.
