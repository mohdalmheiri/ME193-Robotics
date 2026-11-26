"""Send one command to the pet over MQTT and print its reply.

Uses the same broker, port and websockets transport as the pet, so it also
checks that websockets get through your network.

Run from the project folder (with the pet running in another terminal):
    python tests/send_command.py "text: Hi"
    python tests/send_command.py "dance"          # should be refused
    python tests/send_command.py --status         # just print the pet's status
"""

import argparse
import random
import sys
import threading

import paho.mqtt.client as mqtt

BROKER = "test.mosquitto.org"
PORT = 8080
CMD_TOPIC = "ME193/q/mohammed/cmd"
REPLY_TOPIC = "ME193/q/mohammed"
STATUS_TOPIC = "ME193/q/mohammed/status"
REPLY_TIMEOUT = 20      # seconds; long text takes a while to scroll


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", help='e.g. "text: Hi"')
    parser.add_argument("--status", action="store_true", help="print the retained status and exit")
    args = parser.parse_args()
    if not args.command and not args.status:
        parser.error('give a command (e.g. "text: Hi") or --status')

    topic = STATUS_TOPIC if args.status else REPLY_TOPIC
    subscribed = threading.Event()   # set once the broker confirms our subscription
    got = threading.Event()          # set when the answer arrives
    answer = {}

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        subscribed.set()

    def on_message(client, userdata, msg):
        answer["text"] = msg.payload.decode("utf-8", errors="replace")
        got.set()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"pet-tester-{random.randrange(16 ** 6):06x}",
                         transport="websockets")
    client.ws_set_options(path="/mqtt")
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=30)   # waits for the connection (raises if it fails)
    client.loop_start()
    client.subscribe(topic)
    # Subscribe BEFORE sending, or a fast reply could arrive before we listen.
    if not subscribed.wait(10):
        sys.exit("Broker never confirmed the subscription.")

    if not args.status:
        client.publish(CMD_TOPIC, args.command)
        print(f"sent to {CMD_TOPIC}: {args.command!r}")

    if got.wait(REPLY_TIMEOUT):
        print(f"{topic}: {answer['text']!r}")
    else:
        print(f"No message on {topic} after {REPLY_TIMEOUT} s. Is pet.py running?")
    client.loop_stop()
    client.disconnect()
    sys.exit(0 if got.is_set() else 1)


if __name__ == "__main__":
    main()
