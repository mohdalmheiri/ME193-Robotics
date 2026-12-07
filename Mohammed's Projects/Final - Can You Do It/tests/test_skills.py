"""Offline tests: whitelist, parser, multi-step, faces, grammar, baseline and
the pet's "...Want me to?" logic. No network and no model file needed.

Run from the project folder:   python -m unittest discover tests -v
"""

import json
import os
import sys
import unittest
import unittest.mock

# Let the tests import the pet's code from src/
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import baseline                                          # noqa: E402
import llm                                               # noqa: E402
import pet                                               # noqa: E402
from faces import FACES, face_frame                      # noqa: E402
from font import MATRIX_COLS, MATRIX_ROWS                # noqa: E402
from skills import (ARGUMENTS, DONE_REPLY, HIDDEN_FROM_MODEL, MODEL_ARGUMENTS, NEVER_AFTER,   # noqa: E402
                    SKILLS, UNKNOWN, is_command, parse_command, run_command)

CONFUSED = face_frame("confused")


class TestParse(unittest.TestCase):
    def test_name_and_argument(self):
        self.assertEqual(parse_command("text: Hi"), ("text", "Hi"))

    def test_name_is_lowercased_argument_is_not(self):
        self.assertEqual(parse_command("  TEXT :  Hi There "), ("text", "Hi There"))

    def test_only_first_colon_splits(self):
        self.assertEqual(parse_command("text: 10:30"), ("text", "10:30"))

    def test_no_colon(self):
        self.assertEqual(parse_command("clear"), ("clear", ""))


class TestWhitelist(unittest.TestCase):
    def assertRefused(self, message):
        actions, reply = run_command(message)
        self.assertNotEqual(reply, DONE_REPLY)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].frames[0][0], CONFUSED)   # refusals show the confused face
        return reply

    def test_text_runs(self):
        actions, reply = run_command("text: Hi")
        self.assertEqual(reply, DONE_REPLY)
        self.assertEqual(len(actions[0].frames), 1)           # "HI" fits: one still frame

    def test_long_text_scrolls(self):
        actions, reply = run_command("text: Hello there friend")
        self.assertEqual(reply, DONE_REPLY)
        self.assertGreater(len(actions[0].frames), 1)

    def test_every_face_runs(self):
        for name in FACES:
            actions, reply = run_command(f"face: {name}")
            self.assertEqual(reply, DONE_REPLY)
            self.assertEqual(actions[0].new_mood, name)

    def test_clear(self):
        actions, reply = run_command("clear")
        self.assertEqual((reply, actions[0].new_mood), (DONE_REPLY, "blank"))

    def test_unknown_skill_is_refused(self):
        reply = self.assertRefused("dance: now")
        self.assertIn("dance", reply)
        self.assertIn("text", reply)                      # says what it can do

    def test_model_unknown_is_a_polite_refusal(self):
        reply = self.assertRefused(UNKNOWN)
        self.assertIn("happy", reply)                     # lists the faces it can make

    def test_python_code_is_refused(self):
        self.assertRefused("__import__('os').system('ls')")

    def test_bad_arguments_are_refused(self):
        self.assertRefused("face: purple")
        self.assertRefused("text:")
        self.assertRefused("text: " + "x" * 41)

    def test_empty_and_huge_messages_are_refused(self):
        self.assertRefused("")
        self.assertRefused("   ")
        self.assertRefused("text: " + "hi " * 50)          # 156 characters

    def test_whitelist_is_exactly_these(self):
        self.assertEqual(set(SKILLS), {"text", "face", "clear", "report_imu", "report_mood", "reset_yaw",
                                       "help", "drive", "turn", "spin", "stop"})
        self.assertEqual(set(ARGUMENTS), set(SKILLS))

    def test_report_skills_are_special_actions(self):
        for name in ["report_imu", "report_mood", "reset_yaw"]:
            actions, reply = run_command(name)
            self.assertEqual((reply, actions[0].special), (DONE_REPLY, name))


class TestMultiStep(unittest.TestCase):
    def test_two_steps_run_in_order(self):
        actions, reply = run_command("text: Hi ; face: sleepy")
        self.assertEqual(reply, DONE_REPLY)
        self.assertEqual(len(actions), 2)
        self.assertEqual(len(actions[0].frames), 1)       # first the text
        self.assertEqual(actions[1].new_mood, "sleepy")   # then the face

    def test_one_bad_step_refuses_both(self):
        actions, reply = run_command("text: Hi ; dance")
        self.assertNotEqual(reply, DONE_REPLY)
        self.assertEqual(len(actions), 1)                 # only the confused face, no "HI"

    def test_three_steps_are_refused(self):
        _, reply = run_command("clear ; face: sad ; text: hi")
        self.assertIn("2 things", reply)

    def test_is_command(self):
        self.assertTrue(is_command("face: happy"))
        self.assertTrue(is_command("clear ; text: ok"))
        self.assertFalse(is_command("put a smiley up"))
        self.assertFalse(is_command(UNKNOWN))


class TestFaces(unittest.TestCase):
    def test_faces_are_8_by_13(self):
        for name, rows in FACES.items():
            self.assertEqual(len(rows), MATRIX_ROWS, name)
            for row in rows:
                self.assertEqual(len(row), MATRIX_COLS, f"{name}: {row!r}")

    def test_frames_are_104_bits(self):
        for name in list(FACES) + ["blank"]:
            bits = face_frame(name)
            self.assertEqual(len(bits), MATRIX_ROWS * MATRIX_COLS)
            self.assertLessEqual(set(bits), {"0", "1"})


class TestGrammarAndPrompt(unittest.TestCase):
    def test_grammar_has_every_model_skill_and_face(self):
        grammar = llm.build_grammar()
        for skill in MODEL_ARGUMENTS:
            self.assertIn("cmd-" + skill.replace("_", "-"), grammar)
            self.assertIn(f'"{skill}', grammar)
        for face in FACES:
            self.assertIn(f'"{face}"', grammar)
        self.assertIn(f'"{UNKNOWN}"', grammar)

    def test_prompt_lists_every_model_skill_and_face(self):
        for word in list(MODEL_ARGUMENTS) + list(FACES):
            self.assertIn(word, llm.SYSTEM_PROMPT)

    def test_hidden_skills_are_not_offered_to_the_model(self):
        for skill in HIDDEN_FROM_MODEL:
            self.assertNotIn(skill, llm.build_grammar())
            self.assertNotIn(skill, llm.SYSTEM_PROMPT)

    def test_old_prompt_lines_unchanged(self):
        # The first three skills are described exactly as in runs 1-3
        for line in ["text: <words>  (show up to 40 characters of text)",
                     "face: <name>  (show a face: happy, sad, sleepy, dizzy, confused)",
                     "clear  (turn the face off)"]:
            self.assertIn(line, llm.SYSTEM_PROMPT)

    def test_examples_are_valid_answers(self):
        for message, answer in llm.EXAMPLES:
            self.assertTrue(answer == UNKNOWN or is_command(answer), answer)

    def test_examples_are_not_test_rows(self):
        import csv
        here = os.path.dirname(os.path.abspath(__file__))
        test_messages = set()
        for name in ["commands.csv", "commands_hard.csv", "commands_dev.csv",
                     "commands_imu.csv", "commands_imu_dev.csv", "commands_v2.csv",
                     "commands_hard_v2.csv", "commands_drive.csv", "commands_drive_dev.csv"]:
            with open(os.path.join(here, name), newline="") as f:
                test_messages |= {row["message"].lower() for row in csv.DictReader(f)}
        for message, _ in llm.EXAMPLES:
            self.assertNotIn(message.lower(), test_messages)

    def test_llama_cpp_accepts_the_grammar(self):
        try:
            from llama_cpp import LlamaGrammar
        except ImportError:
            self.skipTest("llama-cpp-python not installed")
        LlamaGrammar.from_string(llm.build_grammar(), verbose=False)   # raises if invalid


class TestBaseline(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(baseline.translate("write GO TEAM"), "text: GO TEAM")
        self.assertEqual(baseline.translate("please look happy"), "face: happy")
        self.assertEqual(baseline.translate("say hi and then smile"), "text: hi ; face: happy")
        self.assertEqual(baseline.translate("make me a sandwich"), UNKNOWN)

    def test_imu_rules(self):
        self.assertEqual(baseline.translate("what's your pitch and roll?"), "report_imu")
        self.assertEqual(baseline.translate("how are you"), "report_mood")
        self.assertEqual(baseline.translate("say how you're feeling"), "report_mood")
        self.assertEqual(baseline.translate("reset your yaw"), "reset_yaw")
        self.assertEqual(baseline.translate('write "MOOD"'), "text: MOOD")   # quotes win

    def test_output_is_always_allowed(self):
        for message in ["", "?!", "and then and", "say", "smile frown sleep spin clear"]:
            answer = baseline.translate(message)
            self.assertTrue(answer == UNKNOWN or is_command(answer), (message, answer))


class FakeTranslator:
    """Stands in for llm.Translator: always gives the same answer, with every
    token at the same probability (so product, min and mean are easy to predict)."""
    def __init__(self, command, token_prob, n_tokens=1):
        self.command = command
        self.probs = {"raw": [token_prob] * n_tokens, "decision": [token_prob]}

    def translate(self, message):
        return self.command, self.probs, 0.01


class FakeClient:
    def publish(self, *args, **kwargs):
        pass


class Args:
    """The command-line settings understand() reads."""
    confidence, low, high = "min", 0.2, 0.5
    rules_first = False


class RulesFirstArgs(Args):
    rules_first = True


class TestConfidence(unittest.TestCase):
    def test_methods(self):
        probs = {"raw": [0.9, 0.5, 0.8], "decision": [0.95, 0.7]}
        self.assertAlmostEqual(llm.confidence(probs, "product"), 0.36)
        self.assertEqual(llm.confidence(probs, "min"), 0.5)
        self.assertAlmostEqual(llm.confidence(probs, "mean"), 2.2 / 3)
        self.assertEqual(llm.confidence(probs, "decision"), 0.7)    # weakest decision

    def test_decision_points(self):
        self.assertTrue(llm._is_decision_point(""))                  # choosing the skill
        self.assertTrue(llm._is_decision_point("face:"))             # choosing the face
        self.assertTrue(llm._is_decision_point("text: Hi ;"))        # choosing the 2nd skill
        self.assertFalse(llm._is_decision_point("face"))             # ":" is forced
        self.assertFalse(llm._is_decision_point("text: H"))          # copied text

    def test_product_punishes_length_min_and_mean_do_not(self):
        short = {"raw": [0.9] * 5, "decision": [0.9]}
        long = {"raw": [0.9] * 10, "decision": [0.9, 0.9]}
        self.assertLess(llm.confidence(long, "product"), llm.confidence(short, "product"))
        self.assertEqual(llm.confidence(long, "min"), llm.confidence(short, "min"))
        self.assertAlmostEqual(llm.confidence(long, "mean"), llm.confidence(short, "mean"))


class TestUnderstand(unittest.TestCase):
    def run_understand(self, message, translator, pending=None, now=0.0):
        return pet.understand(message, translator, pending, Args, FakeClient(), now=now)

    def test_stage1_runs_message_as_typed(self):
        self.assertEqual(self.run_understand("text: Hi", None).command, "text: Hi")

    def test_valid_command_skips_the_model(self):
        model = FakeTranslator("face: sad", 0.99)        # would give a different answer
        self.assertEqual(self.run_understand("clear", model).command, "clear")

    def test_status_request_is_answered_without_the_model(self):
        decision = self.run_understand("/status", FakeTranslator("face: sad", 0.99))
        self.assertIsNone(decision.command)                 # nothing runs, the model's answer is ignored
        self.assertEqual(json.loads(decision.reply).keys(), pet.pet_state.keys())
        self.assertFalse(decision.confused)                 # no confused face

    def test_confident_answer_runs(self):
        decision = self.run_understand("smile!", FakeTranslator("face: happy", 0.9))
        self.assertEqual((decision.command, decision.pending), ("face: happy", None))

    def test_very_unsure_answer_is_refused_as_unknown(self):
        decision = self.run_understand("make me a sandwich", FakeTranslator("text: sandwich", 0.1))
        self.assertEqual(decision.command, UNKNOWN)     # run_command turns this into a refusal
        self.assertIsNone(decision.pending)

    def test_unknown_never_asks(self):
        decision = self.run_understand("make me a sandwich", FakeTranslator(UNKNOWN, 0.9))
        self.assertEqual(decision.command, UNKNOWN)

    def test_unsure_answer_asks_then_yes_runs_it(self):
        model = FakeTranslator("face: happy", 0.3)
        decision = self.run_understand("smile!", model)
        self.assertIsNone(decision.command)
        self.assertIn('The closest thing I can do is "face: happy". Want me to?', decision.reply)
        self.assertEqual(decision.pending["command"], "face: happy")
        self.assertEqual(self.run_understand("yes", model, decision.pending).command, "face: happy")

    def ask(self):
        return self.run_understand("smile!", FakeTranslator("face: happy", 0.3)).pending

    def test_no_drops_the_question(self):
        decision = self.run_understand("no", FakeTranslator("clear", 0.9), self.ask())
        self.assertIsNone(decision.command)
        self.assertIsNone(decision.pending)
        self.assertFalse(decision.confused)

    def test_a_new_message_drops_the_question(self):
        decision = self.run_understand("face: sad", FakeTranslator("clear", 0.9), self.ask())
        self.assertEqual((decision.command, decision.pending), ("face: sad", None))

    def test_the_question_expires(self):
        late = pet.settings.PENDING_SECONDS + 1
        decision = self.run_understand("yes", FakeTranslator("clear", 0.9), self.ask(), now=late)
        self.assertIsNone(decision.command)             # nothing left to confirm
        self.assertIn("nothing to say yes to", decision.reply)

    def test_rules_first_skips_the_model_when_a_rule_matches(self):
        model = FakeTranslator("face: sad", 0.99)        # would give a different answer
        decision = pet.understand("please look happy", model, None, RulesFirstArgs, FakeClient(), now=0.0)
        self.assertEqual(decision.command, "face: happy")

    def test_rules_first_asks_the_model_when_no_rule_matches(self):
        model = FakeTranslator("clear", 0.99)
        decision = pet.understand("make it all go dark", model, None, RulesFirstArgs, FakeClient(), now=0.0)
        self.assertEqual(decision.command, "clear")

    def test_rules_only_without_a_model(self):
        decision = pet.understand("please look happy", None, None, RulesFirstArgs, FakeClient(), now=0.0)
        self.assertEqual(decision.command, "face: happy")
        decision = pet.understand("make me a sandwich", None, None, RulesFirstArgs, FakeClient(), now=0.0)
        self.assertEqual(decision.command, "make me a sandwich")   # refused by the whitelist

    def test_yes_with_no_question(self):
        decision = self.run_understand("yes", FakeTranslator("clear", 0.9))
        self.assertIsNone(decision.command)


# ---------------------------------------------------------------------------
# Motion sensor, personality and hardware (no board needed)
# ---------------------------------------------------------------------------
import random                                            # noqa: E402
import time                                              # noqa: E402

import hardware                                          # noqa: E402
import imu                                               # noqa: E402
import personality                                       # noqa: E402
import settings                                          # noqa: E402

STANDING = os.path.join(settings.HW6_RAW, "Mohammed_Standing_20261021_011929.csv")
RUNNING = os.path.join(settings.HW6_RAW, "Mohammed_Running_20261021_005452.csv")


def feed_seconds(state, readings, seconds_per_batch=0.1):
    """Feed readings in 0.1 s batches, like the IMU thread; yields after each batch."""
    step = int(seconds_per_batch * 100)
    for i in range(0, len(readings), step):
        state.feed(readings[i:i + step])
        yield i + step


@unittest.skipUnless(os.path.exists(STANDING) and os.path.exists(RUNNING), "HW6 recordings not found")
class TestImuOnRecordings(unittest.TestCase):
    """The shake / dizzy / orientation logic on Mohammed's real HW6 recordings."""

    def test_standing_never_shakes_and_calibrates(self):
        state = imu.ImuState()
        for _ in feed_seconds(state, hardware.load_recording(STANDING, 0, 30)):
            self.assertFalse(state.snapshot()["shaking"])
        snap = state.snapshot()
        self.assertTrue(snap["calibrated"])
        self.assertFalse(snap["dizzy"])
        # With the bias removed, 28 s of standing still drifts yaw by only a little
        self.assertLess(abs(snap["yaw"]), 10)

    def test_running_makes_it_dizzy_then_it_calms_down(self):
        state = imu.ImuState()
        list(feed_seconds(state, hardware.load_recording(STANDING, 0, 5)))
        list(feed_seconds(state, hardware.load_recording(RUNNING, 2, 6)))
        self.assertTrue(state.snapshot()["dizzy"])
        list(feed_seconds(state, hardware.load_recording(STANDING, 5, 40)))
        self.assertFalse(state.snapshot()["dizzy"])          # calm again after 40 s still

    def test_reset_yaw(self):
        state = imu.ImuState()
        list(feed_seconds(state, hardware.load_recording(RUNNING, 0, 10)))
        state.reset_yaw()
        self.assertEqual(state.snapshot()["yaw"], 0.0)

    def test_calibration_waits_for_stillness(self):
        state = imu.ImuState()
        list(feed_seconds(state, hardware.load_recording(RUNNING, 2, 5)))
        self.assertFalse(state.snapshot()["calibrated"])     # moving: no calibration yet


class TestPersonality(unittest.TestCase):
    def make(self):
        return personality.Personality(now=0.0, rng=random.Random(193))   # fixed seed

    def test_blinks_at_the_same_moments_every_run(self):
        def blink_times():
            p, times = self.make(), []
            for i in range(300):                             # 30 s in 0.1 s steps
                face, closed = p.face("happy", dizzy=False, now=i / 10)
                if closed and (not times or i / 10 - times[-1] > 1):
                    times.append(i / 10)
            return times
        first = blink_times()
        self.assertEqual(first, blink_times())               # same seed, same blinks
        self.assertGreaterEqual(len(first), 3)                # every 3-7 s over 30 s
        gaps = [b - a for a, b in zip(first, first[1:])]
        self.assertTrue(all(settings.BLINK_MIN_S - 0.11 <= g <= settings.BLINK_MAX_S + 0.11 for g in gaps))

    def test_faces_without_open_eyes_never_blink(self):
        p = self.make()
        for i in range(300):
            self.assertFalse(p.face("dizzy", dizzy=True, now=i / 10)[1])

    def test_sleepy_after_silence_and_greeting(self):
        p = self.make()
        self.assertEqual(p.face("sad", False, now=settings.SLEEPY_AFTER_S - 1)[0], "sad")
        self.assertEqual(p.face("sad", False, now=settings.SLEEPY_AFTER_S + 1)[0], "sleepy")
        self.assertTrue(p.on_message(now=settings.SLEEPY_AFTER_S + 2))      # long silence: greet
        self.assertFalse(p.on_message(now=settings.SLEEPY_AFTER_S + 3))     # not again right after

    def test_dizzy_beats_sleepy_and_chosen(self):
        p = self.make()
        self.assertEqual(p.face("happy", True, now=settings.SLEEPY_AFTER_S + 1)[0], "dizzy")

    def test_a_command_result_shows_even_when_dizzy(self):
        p = self.make()
        p.on_command_done(now=10.0)
        self.assertEqual(p.face("happy", True, now=10.5)[0], "happy")       # held
        self.assertEqual(p.face("happy", True, now=10.0 + settings.COMMAND_HOLD_S + 0.1)[0], "dizzy")


class TestHardware(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(STANDING), "HW6 recordings not found")
    def test_fake_imu_replays_at_real_speed(self):
        fake = hardware.FakeIMU([(STANDING, 0, 10)])
        fake.read_batch()                                    # starts the clock
        fake.start -= 0.5                                    # pretend 0.5 s passed
        self.assertEqual(len(fake.read_batch()), 50)          # 100 readings per second

    # the recordings come from the old flat mount: test the parsing, not today's IMU_AXES
    @unittest.mock.patch.object(settings, "IMU_AXES", ("x", "y", "z"))
    def test_real_imu_parses_hw6_batches(self):
        class FakeBridge:
            @staticmethod
            def call(name):
                return [7, 0.1, 0.2, 0.9, 1.0, 2.0, 3.0, 8, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
        real = hardware.RealIMU.__new__(hardware.RealIMU)    # skip __init__ (no Bridge here)
        real.Bridge = FakeBridge
        self.assertEqual(real.read_batch(), [(0.1, 0.2, 0.9, 1.0, 2.0, 3.0), (0.0, 0.0, 1.0, 0.0, 0.0, 0.0)])

    def test_report_text(self):
        snap = {"calibrated": True, "pitch": 3.2, "roll": -1.4, "yaw": 12.0}
        self.assertTrue(imu.describe_orientation(snap).startswith("Pitch 3°, roll -1°, turned 12°"))
        self.assertIn("calibrating", imu.describe_orientation({"calibrated": False}))


class TestImuReadModes(unittest.TestCase):
    """Both ways of fetching motion readings feed the same ImuState."""

    class StillIMU:
        def read_batch(self):
            return [(0.0, 0.0, 1.0, 0.0, 0.0, 0.0)] * 10        # 0.1 s lying still

    class Screen:
        def draw(self, bits):
            pass

    def make_pet(self):
        args = type("A", (), {"rules_first": False, "llm": None})()
        return pet.Pet(args, self.Screen(), self.StillIMU(), translator=None, rng=random.Random(1))

    def test_step_mode_polls_from_idle(self):
        old = settings.IMU_READ_MODE
        settings.IMU_READ_MODE = "step"
        try:
            p = self.make_pet()
            for i in range(40):                                  # idle() is what step() calls when no message waits
                p.last_imu_read = -1.0                           # pretend IMU_POLL_SECONDS has passed
                p.idle()
            self.assertTrue(p.imu.snapshot()["calibrated"])      # 4 s of still readings: calibrated after 2 s
        finally:
            settings.IMU_READ_MODE = old

    def test_thread_mode_does_not_poll_from_idle(self):
        old = settings.IMU_READ_MODE
        settings.IMU_READ_MODE = "thread"
        try:
            p = self.make_pet()
            for i in range(40):
                p.idle()
            self.assertFalse(p.imu.snapshot()["calibrated"])     # idle() left it to the thread
        finally:
            settings.IMU_READ_MODE = old


# ---------------------------------------------------------------------------
# Wheels: commands, caps, keyword rules, the motor loop (simulated, fake clock)
# ---------------------------------------------------------------------------
import motion                                            # noqa: E402
import skills                                            # noqa: E402


class FakeClock:
    """Simulated time: sleep() moves the clock forward instantly."""
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class TestDriveCommands(unittest.TestCase):
    def test_units_become_seconds(self):
        p = skills.plan_drive("forward 10 cm")
        self.assertEqual((p["direction"], p["capped"]), (1, False))
        self.assertAlmostEqual(p["seconds"], 10 / settings.CM_PER_S)
        self.assertAlmostEqual(skills.plan_drive("backward 3 in")["seconds"], 3 * 2.54 / settings.CM_PER_S)
        self.assertEqual(skills.plan_drive("backward 1 s")["direction"], -1)

    def test_default_distance(self):
        self.assertAlmostEqual(skills.plan_drive("forward")["seconds"], settings.DEFAULT_DRIVE_CM / settings.CM_PER_S)

    def test_caps(self):
        p = skills.plan_drive("forward 2 ft")                 # 61 cm, more than MAX_DRIVE_CM = 50
        self.assertTrue(p["capped"])
        self.assertLessEqual(p["seconds"], settings.MAX_DRIVE_S)
        self.assertLessEqual(p["seconds"] * settings.CM_PER_S, settings.MAX_DRIVE_CM + 1e-9)
        self.assertTrue(skills.plan_drive("forward 99 s")["capped"])
        t = skills.plan_turn("right 720")
        self.assertEqual((t["degrees"], t["capped"]), (-settings.MAX_TURN_DEG, True))
        self.assertEqual(skills.plan_turn("left")["degrees"], settings.DEFAULT_TURN_DEG)

    def test_bad_moves_are_refused(self):
        for bad in ["drive: sideways", "drive: forward 0 cm", "drive: forward 5 miles", "turn: up", "turn: left 0"]:
            actions, reply = run_command(bad)
            self.assertNotEqual(reply, DONE_REPLY, bad)

    def test_canonical_forms(self):
        self.assertEqual(skills.canonical_step("turn: left"), "turn: left 90")
        self.assertEqual(skills.canonical_step("drive: forward"), "drive: forward 20 cm")
        self.assertEqual(skills.canonical_step("drive: forward 2.0 ft"), "drive: forward 2 ft")

    def test_grammar_accepts_moves(self):
        grammar = llm.build_grammar()
        self.assertIn('cmd-drive ::= "drive: "', grammar)
        self.assertIn("num ::=", grammar)


class TestDriveRules(unittest.TestCase):
    def test_moves(self):
        self.assertEqual(baseline.translate("drive forward two feet"), "drive: forward 2 ft")
        self.assertEqual(baseline.translate("turn right 45 degrees"), "turn: right 45")
        self.assertEqual(baseline.translate("spin around"), "spin")
        self.assertEqual(baseline.translate("do a backflip"), UNKNOWN)

    def test_not_moves(self):
        self.assertEqual(baseline.translate("go to sleep"), "face: sleepy")        # "go" without a direction
        self.assertEqual(baseline.translate("turn off your face"), "clear")       # "turn" without left/right

    def test_typos_in_moving_words(self):
        self.assertEqual(baseline.translate("drive forwrd 2 feet"), "drive: forward 2 ft")
        self.assertEqual(baseline.translate("go backwrds 3 inchs"), "drive: backward 3 in")
        self.assertEqual(baseline.translate("rotaet left"), "turn: left")           # two letters swapped
        # short words are never "fixed": "fo" is not "go", "on" is not "in"
        self.assertEqual(baseline._fix_typo("fo"), "fo")
        self.assertEqual(baseline._fix_typo("hello"), "hello")

    def test_direction_and_distance_is_a_drive(self):
        self.assertEqual(baseline.translate("creep backward 5 inches"), "drive: backward 5 in")
        self.assertEqual(baseline.translate("head backwards for 2 seconds"), "drive: backward 2 s")
        self.assertEqual(baseline.translate("write forward 5 cm"), "text: forward 5 cm")   # words to show
        self.assertEqual(baseline.translate("look forward"), UNKNOWN)                 # no distance, no verb

    def test_scoot_added_after_the_holdout(self):
        self.assertEqual(baseline.translate("scoot forward a bit"), "drive: forward")
        self.assertEqual(baseline.translate("scooch back 5 cm"), "drive: backward 5 cm")
        self.assertEqual(baseline.translate("shoot forward"), UNKNOWN)      # not a typo of scoot
        self.assertEqual(baseline.translate("scout ahead"), UNKNOWN)

    def test_turn_around(self):
        self.assertEqual(baseline.translate("turn around"), "turn: left 180")
        self.assertEqual(baseline.translate("turn around to the right"), "turn: right 180")
        self.assertEqual(baseline.translate("spin around"), "spin")

    def test_any_stop_word_stops(self):
        for m in ["stop", "STOP!", "please halt", "freeze", "write STOP"]:
            self.assertEqual(baseline.translate(m), "stop", m)
            self.assertTrue(baseline.is_stop(m))

    def test_stop_is_not_a_no(self):
        self.assertNotIn("stop", pet.NO_WORDS)


@unittest.skipUnless(os.path.exists(STANDING), "HW6 recordings not found")
class TestMotorLoop(unittest.TestCase):
    """The real motor-loop code on the simulated robot, in simulated time."""

    def make(self, should_stop=lambda: None):
        clock = FakeClock()
        sim = hardware.SimRobot(clock=clock)
        device = hardware.FakeIMU([(STANDING, 0, None)], sim=sim, clock=clock)
        state = imu.ImuState()
        for _ in range(30):                                   # 3 s still: the gyro calibrates
            clock.sleep(0.1)
            state.feed(device.read_batch())
        motors = hardware.FakeMotors(sim)
        driver = motion.Driver(motors, lambda: state.feed(device.read_batch()), state, should_stop,
                               clock=clock, sleep=clock.sleep, log=lambda *a: None)
        return clock, sim, driver

    # The simulated robot has none of the real board's 70-130 ms of delay (the real
    # TURN_COAST_DEG covers it), so the turn logic is tested with the sim's own small coast
    @unittest.mock.patch.object(settings, "TURN_COAST_DEG", 5.0)
    def test_turn_stops_at_the_angle(self):
        _, sim, driver = self.make()
        turned, reason = driver.turn(90)
        self.assertIsNone(reason)
        self.assertAlmostEqual(sim.heading, 90, delta=8)       # the sim has no coasting, so a bit short
        self.assertEqual((sim.left, sim.right), (0, 0))        # stopped afterwards

    def test_p_controller_keeps_it_straight(self):
        _, sim, driver = self.make()
        driver.drive(1, 2.0)
        with_p = abs(sim.heading)
        old_kp = settings.KP
        settings.KP = 0.0
        try:
            _, sim2, driver2 = self.make()
            driver2.drive(1, 2.0)
        finally:
            settings.KP = old_kp
        self.assertLess(with_p, 5)                             # the weaker right wheel is corrected...
        self.assertGreater(abs(sim2.heading), 3 * with_p)      # ...and without P it curves away

    def test_stop_flag_ends_a_drive_early(self):
        holder = {}
        clock, sim, driver = self.make(should_stop=lambda: "you said stop" if holder["clock"]() > 3.5 else None)
        holder["clock"] = clock
        driven, reason, _ = driver.drive(1, 2.0)              # starts at t=3 s
        self.assertEqual(reason, "you said stop")
        self.assertLess(driven, 0.7)
        self.assertEqual((sim.left, sim.right), (0, 0))

    def test_motors_stop_after_an_error(self):
        _, sim, driver = self.make()
        def broken():
            raise RuntimeError("sensor fell off")
        driver.read_imu = broken
        with self.assertRaises(RuntimeError):
            driver.drive(1, 1.0)
        self.assertEqual((sim.left, sim.right), (0, 0))        # the finally stopped them

    def test_turn_gives_up_without_a_gyro(self):
        _, sim, driver = self.make()
        driver.read_imu = lambda: None                         # the gyro never changes
        turned, reason = driver.turn(90)
        self.assertIn("longer than", reason)
        self.assertEqual((sim.left, sim.right), (0, 0))


class TestPetStopping(unittest.TestCase):
    class Screen:
        def draw(self, bits):
            pass

    def make_pet(self):
        args = type("A", (), {"rules_first": False, "llm": None})()
        clock_sim = hardware.SimRobot()
        return pet.Pet(args, self.Screen(), hardware.FakeIMU([], sim=clock_sim), translator=None,
                       rng=random.Random(1), motors=hardware.FakeMotors(clock_sim))

    def test_stop_word_newer_than_the_command_stops(self):
        p = self.make_pet()
        p.message_arrived = 10.0
        old = pet.stop_requested_at
        try:
            pet.stop_requested_at = 9.0                        # an older stop: ignored
            self.assertIsNone(p.should_stop())
            pet.stop_requested_at = 10.5                       # a newer one: stop
            self.assertEqual(p.should_stop(), "you said stop")
        finally:
            pet.stop_requested_at = old

    def test_lost_connection_stops(self):
        p = self.make_pet()
        p.client = type("C", (), {"is_connected": lambda self: False})()
        self.assertEqual(p.should_stop(), "I'm not connected to MQTT")

    def test_stop_skips_the_model_in_every_mode(self):
        model = FakeTranslator("drive: forward", 0.99)        # would say something else
        for args in (Args, RulesFirstArgs):
            self.assertEqual(pet.understand("please stop!", model, None, args, FakeClient(), now=0.0).command, "stop")
        self.assertEqual(pet.understand("halt", None, None, Args, FakeClient(), now=0.0).command, "stop")

    def test_dark_makes_it_sleepy(self):
        per = personality.Personality(now=0.0, rng=random.Random(2))
        self.assertEqual(per.face("happy", False, now=1.0, dark=True)[0], "sleepy")
        self.assertEqual(per.face("happy", True, now=1.0, dark=True)[0], "dizzy")   # dizzy still wins


class TestCantDo(unittest.TestCase):
    """Physically impossible requests are refused at once, in every mode."""

    def test_refused_in_every_mode_before_the_model(self):
        model = FakeTranslator("spin", 0.99)                  # the model would guess something close
        for translator, args in [(model, Args), (model, RulesFirstArgs), (None, Args), (None, RulesFirstArgs)]:
            d = pet.understand("do a backflip", translator, None, args, FakeClient(), now=0.0)
            self.assertIsNone(d.command)
            self.assertIn("two wheels", d.reply)
            self.assertIn("drive", d.reply)                   # lists what it can do
            self.assertTrue(d.confused)

    def test_stop_still_wins(self):
        self.assertEqual(pet.understand("stop jumping", None, None, Args, FakeClient(), now=0.0).command, "stop")

    def test_real_moves_are_not_blocked(self):
        for m in ["drive forward", "turn left 45 degrees", "spin around", "go back 10 cm"]:
            self.assertFalse(baseline.is_cant_do(m), m)

    def test_ask_band_wording(self):
        d = pet.understand("smile!", FakeTranslator("face: happy", 0.3), None, Args, FakeClient(), now=0.0)
        self.assertEqual(d.reply, 'I\'m not sure I can do that. The closest thing I can do is "face: happy". Want me to?')


class TestProfDevFixes(unittest.TestCase):
    """Fixes from the professor-style dev set (tests/commands_prof_dev.csv)."""

    def test_help_is_friendly_and_hidden_from_the_model(self):
        self.assertEqual(baseline.translate("what can you do?"), "help")
        self.assertEqual(baseline.translate("help"), "help")
        self.assertIn("help", HIDDEN_FROM_MODEL)
        self.assertNotIn("cmd-help", llm.build_grammar())
        actions, reply = run_command("help")
        self.assertEqual(reply, DONE_REPLY)
        self.assertEqual(actions[0].special, "help")
        from skills import HELP_REPLY
        self.assertFalse(HELP_REPLY.startswith("Sorry"))
        for face in ["happy", "sad", "sleepy", "dizzy", "confused"]:
            self.assertIn(face, HELP_REPLY)

    def test_wiggle_is_two_small_opposite_turns(self):
        self.assertEqual(baseline.translate("wiggle"),
                         f"turn: left {settings.WIGGLE_DEG} ; turn: right {settings.WIGGLE_DEG}")
        self.assertLessEqual(settings.WIGGLE_DEG, 45)
        self.assertTrue(is_command(baseline.translate("wiggle")))
        self.assertTrue(is_command(baseline.translate("wiggle and smile")))   # still at most 2 steps

    def test_drive_in_a_circle_suggests_spin(self):
        # added after the holdout run
        d = pet.understand("drive in a circle", None, None, RulesFirstArgs, FakeClient(), now=0.0)
        self.assertIsNone(d.command)
        self.assertIn('try "spin"', d.reply)
        from skills import CAN_DO
        self.assertIn(CAN_DO, d.reply)
        self.assertFalse(baseline.is_circle_drive("do a full circle"))   # that one is spin

    def test_refusals_say_what_the_pet_can_do(self):
        for bad in ["drive: forward 0 cm", "turn: left 0"]:
            with self.assertRaises(Exception) as caught:
                run_command_or_raise(bad)
            self.assertIn("like this", str(caught.exception), bad)


def run_command_or_raise(command):
    from skills import plan
    return plan(command)


class TestNeverClearAfterFace(unittest.TestCase):
    """"face: sad ; clear" would show the face and wipe it at once (skills.NEVER_AFTER)."""

    def test_rules_drop_the_clear(self):
        self.assertEqual(baseline.translate("look sad then clear the screen"), "face: sad")
        self.assertEqual(baseline.translate("clear the screen, then show a happy face"),
                         "clear ; face: happy")                     # the other order is fine

    def test_grammar_has_no_clear_after_face(self):
        grammar = llm.build_grammar()
        self.assertIn('cmd-face " ; " command-no-clear', grammar)
        no_clear = next(line for line in grammar.splitlines() if line.startswith("command-no-clear ::="))
        self.assertNotIn("cmd-clear", no_clear)
        self.assertIn("cmd-face", no_clear)
        root = grammar.splitlines()[0]
        self.assertIn('cmd-clear', root)                            # clear may still come first

    def test_examples_follow_the_rule(self):
        for _, answer in llm.EXAMPLES:
            steps = [s.split(":")[0].strip() for s in answer.split(";")]
            for before, after in zip(steps, steps[1:]):
                self.assertNotIn(after, NEVER_AFTER.get(before, ()), answer)


class TestImuAxes(unittest.TestCase):
    """The IMU_AXES setting for the sensor taped to the deck."""

    def test_identity_and_a_turned_sensor(self):
        r = (0.1, 0.2, 0.9, 1.0, 2.0, 3.0)
        self.assertEqual(hardware.remap_axes(r, ("x", "y", "z")), r)
        # sensor turned 90 degrees on the deck: its -y points forward, its x points left
        self.assertEqual(hardware.remap_axes(r, ("-y", "x", "z")), (-0.2, 0.1, 0.9, -2.0, 1.0, 3.0))

    def test_rotations_are_accepted(self):
        for axes in [("x", "y", "z"), ("-y", "x", "z"), ("y", "-x", "z"), ("-x", "-y", "z"), ("x", "-y", "-z")]:
            hardware.check_axes(axes)                          # no error

    def test_mirrors_and_typos_are_refused(self):
        for axes in [("x", "y", "-z"), ("y", "x", "z"), ("x", "x", "z"), ("x", "y")]:
            with self.assertRaises(ValueError):
                hardware.check_axes(axes)

    def test_real_imu_applies_the_setting(self):
        class FakeBridge:
            @staticmethod
            def call(name):
                return [1, 0.1, 0.2, 0.9, 1.0, 2.0, 3.0]
        old = settings.IMU_AXES
        settings.IMU_AXES = ("-y", "x", "z")
        try:
            real = hardware.RealIMU.__new__(hardware.RealIMU)  # skip __init__ (no Bridge here)
            real.Bridge = FakeBridge
            self.assertEqual(real.read_batch(), [(-0.2, 0.1, 0.9, -2.0, 1.0, 3.0)])
        finally:
            settings.IMU_AXES = old


class TestBoardBuild(unittest.TestCase):
    """board_app/build.py: the board gets real files, never symlinks (adb push copies links as links)."""

    def test_build_has_real_files_identical_to_src(self):
        import tempfile
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board_app"))
        import build
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "board_app_build")
            build.build(out)
            src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
            for name in ["pet.py", "settings.py", "skills.py", "motion.py", "hardware.py"]:
                path = os.path.join(out, "python", name)
                self.assertFalse(os.path.islink(path), name)
                with open(path, "rb") as a, open(os.path.join(src, name), "rb") as b:
                    self.assertEqual(a.read(), b.read(), name)
            self.assertTrue(os.path.exists(os.path.join(out, "sketch", "sketch.ino")))
            self.assertFalse(os.path.exists(os.path.join(out, "build.py")))        # laptop-only
            self.assertFalse(os.path.exists(os.path.join(out, "deploy_pet.py")))


class TestRealImuDropsBadData(unittest.TestCase):
    """Misaligned batches and impossible readings never reach the shake/dizzy logic."""

    def make(self, batch):
        class FakeBridge:
            @staticmethod
            def call(name):
                return list(batch)
        real = hardware.RealIMU.__new__(hardware.RealIMU)     # skip __init__ (no Bridge here)
        real.Bridge = FakeBridge
        real.dropped_batches = real.dropped_readings = 0
        return real

    def test_misaligned_batch_is_dropped(self):
        real = self.make([1, 0.1, 0.0, 1.0, 1.0, 2.0, 3.0, 2, 0.1, 0.0])   # 10 numbers, not 7 or 14
        self.assertEqual(real.read_batch(), [])
        self.assertEqual(real.dropped_batches, 1)

    # the recordings come from the old flat mount: test the parsing, not today's IMU_AXES
    @unittest.mock.patch.object(settings, "IMU_AXES", ("x", "y", "z"))
    def test_impossible_reading_is_dropped(self):
        good = [1, 0.1, 0.0, 1.1, -3.0, 2.0, 0.0]
        bad = [2, 0.1, 0.0, 1.1, 7119.0, 2.0, 0.0]                         # 7119 deg/s: impossible
        real = self.make(good + bad)
        self.assertEqual(real.read_batch(), [(0.1, 0.0, 1.1, -3.0, 2.0, 0.0)])
        self.assertEqual(real.dropped_readings, 1)

    def test_still_at_1_15_g_calibrates(self):
        state = imu.ImuState()
        state.feed([(0.06, -0.06, 1.15, -3.0, 2.0, -0.2)] * 300)          # the board's real sensor at rest
        self.assertTrue(state.snapshot()["calibrated"])


class TestWakingUp(unittest.TestCase):
    """While the model loads (about 70 s on the board) the pet keeps answering."""

    def test_rules_still_work_while_waking(self):
        d = pet.understand("please look happy", None, None, RulesFirstArgs, FakeClient(), now=0.0, waking=True)
        self.assertEqual(d.command, "face: happy")
        self.assertEqual(pet.understand("clear", None, None, Args, FakeClient(), now=0.0, waking=True).command, "clear")

    def test_model_messages_get_waking_reply(self):
        d = pet.understand("do a little dance", None, None, RulesFirstArgs, FakeClient(), now=0.0, waking=True)
        self.assertIsNone(d.command)
        self.assertIn("waking up", d.reply)
        self.assertFalse(d.confused)

    def test_background_load_sets_state_and_translator(self):
        import threading
        release = threading.Event()
        model = FakeTranslator("face: happy", 0.9)

        def slow_loader(args):
            release.wait(5)                                    # pretend loading takes a while
            return model

        class Screen:
            def draw(self, bits):
                pass
        args = type("A", (), {"rules_first": True, "llm": "qwen"})()
        p = pet.Pet(args, Screen(), hardware.FakeIMU([]), translator=None, rng=random.Random(1))
        thread = p.load_model_in_background(args, loader=slow_loader)
        self.assertTrue(p.waking)
        self.assertIsNone(p.translator)                       # never half-loaded
        self.assertEqual(pet.pet_state["state"], "waking_up")
        release.set()
        thread.join(5)
        self.assertFalse(p.waking)
        self.assertIs(p.translator, model)
        self.assertEqual(pet.pet_state["state"], "idle")


if __name__ == "__main__":
    unittest.main()


class TestAnimations(unittest.TestCase):
    """Personality animations: matrix only, never the wheels, never in the way."""

    class Screen:
        def __init__(self):
            self.frames = []

        def draw(self, bits):
            self.frames.append(bits)

    class ExplodingMotors:
        """Fails the test if anything at all touches it."""
        def __getattr__(self, name):
            raise AssertionError(f"idle code touched the motors ({name})")

    def make_pet(self, motors=None):
        args = type("A", (), {"rules_first": True, "llm": None})()
        screen = self.Screen()
        p = pet.Pet(args, screen, hardware.FakeIMU([]), translator=None, rng=random.Random(5),
                    motors=motors)
        p.client = FakeClient()
        pet.set_state(face="happy")                        # other tests change this shared state
        return p, screen

    def run_idle(self, p, start, end, snap_at=None, step=0.1):
        """Call idle() from `start` to `end` seconds on a fake clock (time.sleep forbidden)."""
        from unittest import mock
        clock = [start]
        real_snapshot = p.imu.snapshot
        def snapshot():
            snap = dict(real_snapshot())
            snap.update(calibrated=True, pitch=0.0, roll=0.0)
            if snap_at:
                snap.update(snap_at(clock[0]))
            return snap
        with mock.patch.object(p.imu, "snapshot", snapshot), \
             mock.patch("pet.time.monotonic", lambda: clock[0]), \
             mock.patch("time.sleep", side_effect=AssertionError("idle code slept")):
            while clock[0] < end:
                p.idle()
                clock[0] += step

    def test_idle_animations_never_touch_the_motors(self):
        p, screen = self.make_pet(motors=self.ExplodingMotors())
        p.personality = personality.Personality(now=0.0, rng=random.Random(5))
        p.waking = p.was_waking = True
        p.personality.start_wake_up(0.0)
        # tilted 40° from t = 100 to 104 s; the model is ready at t = 30 s
        def snap_at(t):
            if 29.9 < t < 30.1:
                p.waking = False
            return {"pitch": 40.0} if 100 <= t < 104 else {}
        p.personality.hold_until = 0.0
        self.run_idle(p, 0.0, settings.SLEEPY_AFTER_S + 10, snap_at=snap_at)
        seen = set(screen.frames)
        for key in ["peek", "whoa", "yawn", "yawn_wide", "blink:happy"]:
            self.assertIn(faces_frame_for(key), seen, key)
        self.assertTrue(any(faces_frame_for(f"glance_{s}:happy") in seen for s in ("left", "right")))

    def test_a_frame_is_only_sent_when_it_changes(self):
        p, screen = self.make_pet()
        self.run_idle(p, 0.0, 60.0)
        for a, b in zip(screen.frames, screen.frames[1:]):
            self.assertNotEqual(a, b)                      # never the same pixels twice in a row
        self.assertLess(len(screen.frames), 60)            # ~600 idle() calls, a few dozen frames

    def test_no_idle_drawing_while_the_wheels_move(self):
        p, screen = self.make_pet()
        p.wheels_moving = True
        self.run_idle(p, 0.0, 120.0)                       # glances and a yawn would be due
        self.assertEqual(screen.frames, [])

    def test_drive_sets_wheels_moving(self):
        p, _ = self.make_pet()
        during = []
        class Driver:
            def drive(self, direction, seconds):
                during.append(p.wheels_moving)
                return seconds, None, 0.0
        p.driver = Driver()
        p.do_drive({"direction": 1, "seconds": 1.0, "asked": "20 cm", "capped": False})
        self.assertEqual(during, [True])
        self.assertFalse(p.wheels_moving)

    def test_a_message_mid_animation_is_handled_first(self):
        p, screen = self.make_pet()
        now = time.monotonic()
        p.personality.last_message = now                   # no "long silence" greeting
        p.personality.play(settings.YAWN_FRAMES, now)      # in the middle of a yawn
        sent = []
        p.client = type("C", (), {"publish": lambda self, topic, msg, **k: sent.append((topic, msg))})()
        screen.frames.clear()
        pet.commands.put(("face: sad", now))
        p.step()
        self.assertEqual(screen.frames[0], faces_frame_for("sad"))   # the command, no yawn frame first
        self.assertIn((pet.REPLY_TOPIC, DONE_REPLY), sent)
        self.assertIsNone(p.personality.anim)              # the yawn was cancelled

    def test_hop_only_after_commands_that_show_nothing_themselves(self):
        d = pet.Decision(command="report_mood")
        self.assertTrue(pet.Pet.wants_flourish(d, run_command("report_mood")[0], "I'm happy. " + DONE_REPLY))
        for cmd in ["face: sad", "text: HI", "clear", "spin"]:
            self.assertFalse(pet.Pet.wants_flourish(pet.Decision(command=cmd), run_command(cmd)[0], DONE_REPLY), cmd)
        self.assertFalse(pet.Pet.wants_flourish(pet.Decision(reply="Sorry"), [], "Sorry"))


def faces_frame_for(key):
    from faces import frame_for
    return frame_for(key)


class TestDizzyAndTilt(unittest.TestCase):
    def test_whoa_wins_over_dizzy_while_tilted(self):
        p = personality.Personality(now=0.0, rng=random.Random(1))
        flat = {"calibrated": True, "pitch": 0.0, "roll": 0.0}
        p.frame("happy", False, 0.0, snap=flat)                     # learns the resting angle
        tilted = dict(flat, pitch=40.0)
        self.assertEqual(p.frame("happy", True, 1.0, snap=tilted), "whoa")
        key = p.frame("happy", True, 2.0, snap=flat)                # put back, still dizzy
        self.assertTrue(key.startswith("dizzy_spin_"), key)

    def test_dizzy_spins_through_its_frames(self):
        from faces import DIZZY_SPIN
        p = personality.Personality(now=0.0, rng=random.Random(1))
        keys = {p.frame("happy", True, t * settings.DIZZY_SPIN_S + 0.01) for t in range(8)}
        self.assertEqual(keys, set(DIZZY_SPIN))

    def test_a_long_tilt_becomes_the_new_rest(self):
        p = personality.Personality(now=0.0, rng=random.Random(1))
        flat = {"calibrated": True, "pitch": 0.0, "roll": 0.0}
        p.frame("happy", False, 0.0, snap=flat)
        tilted = dict(flat, roll=-35.0)
        self.assertEqual(p.frame("happy", False, 1.0, snap=tilted), "whoa")
        self.assertNotEqual(p.frame("happy", False, 1.0 + settings.TILT_MAX_S + 0.1, snap=tilted), "whoa")


class TestStatusFaceName(unittest.TestCase):
    def test_spinning_dizzy_frames_show_as_dizzy(self):
        class Screen:
            def draw(self, bits):
                pass
        args = type("A", (), {"rules_first": True, "llm": None})()
        p = pet.Pet(args, Screen(), hardware.FakeIMU([]), translator=None, rng=random.Random(1))
        p.draw_key("dizzy_spin_2")
        self.assertEqual(pet.pet_state["showing"], "dizzy")
        p.draw_key("glance_left:happy")
        self.assertEqual(pet.pet_state["showing"], "happy")


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board_app"))
import build as board_build                              # noqa: E402
import calibrate                                         # noqa: E402  (laptop calibration script)


class TestCalibrationLogic(unittest.TestCase):
    """board_app/calibrate.py's decisions, without the board or a person."""

    def test_axes_straight_mount(self):
        axes = calibrate.solve_axes(flat=(0.02, 0.01, 1.01), nose_down=(-0.99, 0.0, 0.05),
                                    right_side_down=(0.0, 1.0, 0.02))
        self.assertEqual(axes, ("x", "y", "z"))

    def test_axes_turned_mount(self):
        # the sensor's -y points forward and its x points left (the settings.py example)
        axes = calibrate.solve_axes(flat=(0.0, 0.0, 1.0), nose_down=(0.0, 1.0, 0.0),
                                    right_side_down=(1.0, 0.0, 0.0))
        self.assertEqual(axes, ("-y", "x", "z"))

    def test_axes_refuses_a_mirror_or_a_sloppy_pose(self):
        with self.assertRaises(ValueError):          # a wrong pose gives a mirror image
            calibrate.solve_axes((0, 0, 1), (-1, 0, 0), (0, -1, 0))
        with self.assertRaises(ValueError):          # not held square: no clear "down"
            calibrate.solve_axes((0.6, 0.0, 0.7), (-1, 0, 0), (0, 1, 0))
        with self.assertRaises(ValueError):          # two poses on the same axis
            calibrate.solve_axes((0, 0, 1), (0, 0, -1), (0, 1, 0))

    def test_distance_and_turn_math(self):
        self.assertEqual(calibrate.cm_per_s([41, 39, 40], 2), 20.0)
        self.assertEqual(calibrate.max_drive_s(100, 20.0), 5.5)
        self.assertEqual(calibrate.new_turn_coast(5.0, [90, 180], [100, 190]), 15.0)   # overshot 10
        self.assertEqual(calibrate.new_turn_coast(5.0, [90, 180], [80, 170]), 0.0)     # never below 0
        self.assertEqual(calibrate.new_kp(3.0, "curved"), 4.5)
        self.assertEqual(calibrate.new_kp(3.0, "wiggled"), 2.0)
        self.assertEqual(calibrate.new_kp(3.0, "straight"), 3.0)

    def test_replace_setting_changes_one_line_and_keeps_its_comment(self):
        text = "KP = 3.0                    # CALIBRATE: driving straight\nKPX = 1\n"
        new, old_line, new_line = calibrate.replace_setting(text, "KP", "4.5")
        self.assertEqual(new, "KP = 4.5                    # CALIBRATE: driving straight\nKPX = 1\n")
        self.assertEqual(old_line, "KP = 3.0                    # CALIBRATE: driving straight")
        with self.assertRaises(ValueError):
            calibrate.replace_setting(text, "MISSING", "1")

    def test_nothing_is_saved_without_yes(self):
        import tempfile
        from unittest import mock
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write("CM_PER_S = 20.0             # CALIBRATE\n")
        try:
            with mock.patch.object(calibrate, "SETTINGS", f.name), \
                 mock.patch("builtins.input", return_value="n"), mock.patch("builtins.print"):
                self.assertFalse(calibrate.save_settings({"CM_PER_S": "18.5"}))
            self.assertEqual(open(f.name).read(), "CM_PER_S = 20.0             # CALIBRATE\n")
            answers = iter(["y", "n"])                      # save: yes; redeploy: no
            with mock.patch.object(calibrate, "SETTINGS", f.name), \
                 mock.patch("builtins.input", lambda *a: next(answers)), mock.patch("builtins.print"):
                self.assertTrue(calibrate.save_settings({"CM_PER_S": "18.5"}))
            self.assertEqual(open(f.name).read(), "CM_PER_S = 18.5             # CALIBRATE\n")
        finally:
            os.remove(f.name)

    def test_reset_verdict(self):
        a = {"uptime_s": 100.0, "reading_number": 5000}
        self.assertTrue(calibrate.reset_verdict(a, {"uptime_s": 120.0, "reading_number": 7000}).startswith("no reset"))
        self.assertEqual(calibrate.reset_verdict(a, {"uptime_s": 120.0, "reading_number": 30}), "SKETCH RESET")
        self.assertEqual(calibrate.reset_verdict(a, {"uptime_s": 20.0, "reading_number": 30}), "BOARD REBOOTED")

    def test_calibrate_is_not_copied_to_the_board(self):
        self.assertIn("calibrate.py", board_build.SKIP)


class TestStatusForController(unittest.TestCase):
    def test_status_has_tilt_and_the_matrix_pixels(self):
        from faces import frame_for
        class Screen:
            def draw(self, bits):
                pass
        args = type("A", (), {"rules_first": True, "llm": None})()
        p = pet.Pet(args, Screen(), hardware.FakeIMU([]), translator=None, rng=random.Random(1))
        p.client = FakeClient()
        p.draw_key("sad")
        status = json.loads(pet.status_json())
        self.assertEqual(status["frame"], frame_for("sad"))
        self.assertEqual(len(status["frame"]), 104)
        self.assertIn("pitch", status)
        self.assertIn("roll", status)


class TestMotorSwap(unittest.TestCase):
    def test_directions_from_answers(self):
        f = calibrate.directions_from_answers
        self.assertEqual(f("left", True, "right", True), (1, 1, False))
        self.assertEqual(f("right", True, "left", False), (-1, 1, True))   # swapped, left backwards
        with self.assertRaises(ValueError):
            f("left", True, "left", True)                                   # both moved the same wheel
        self.assertEqual(calibrate.channel_powers(120, -120, True), (-120, 120))

    def test_swapped_motors_trade_channels(self):
        from unittest import mock
        sent = []
        motors = type("M", (), {"set": lambda self, a, b: sent.append((a, b)), "stop": lambda self: None})()
        d = motion.Driver(motors, lambda: None, None, lambda: None)
        with mock.patch.object(settings, "MOTORS_SWAPPED", True), \
             mock.patch.object(settings, "LEFT_MOTOR_SIGN", -1), mock.patch.object(settings, "RIGHT_MOTOR_SIGN", 1):
            d._set(100, 50)                       # left wheel 100 (flipped), right wheel 50
        self.assertEqual(sent, [(50, -100)])      # M1 = right wheel, M2 = left wheel


class TestCalibrationKeepsTheSimulatorRight(unittest.TestCase):
    @unittest.mock.patch.object(settings, "TURN_COAST_DEG", 5.0)     # see TestMotorLoop
    def test_turn_and_drive_work_for_any_wiring(self):
        """The simulated robot is wired the way calibration found the real one, so the
        motor loop tests pass whatever the signs and the swap are."""
        for left, right, swapped in [(1, -1, False), (-1, 1, True), (-1, -1, True)]:
            with unittest.mock.patch.object(settings, "LEFT_MOTOR_SIGN", left), \
                 unittest.mock.patch.object(settings, "RIGHT_MOTOR_SIGN", right), \
                 unittest.mock.patch.object(settings, "MOTORS_SWAPPED", swapped):
                loop = TestMotorLoop("test_turn_stops_at_the_angle")
                loop.test_turn_stops_at_the_angle()
                loop = TestMotorLoop("test_p_controller_keeps_it_straight")
                loop.test_p_controller_keeps_it_straight()

    def test_settings_writer_never_takes_the_next_lines_comment(self):
        text = 'IMU_AXES = ("x", "y", "z")\n# Where the readings are fetched:\nX = 1\n'
        new, old, line = calibrate.replace_setting(text, "IMU_AXES", "('-x', '-y', 'z')")
        self.assertEqual(old, 'IMU_AXES = ("x", "y", "z")')
        self.assertEqual(new, "IMU_AXES = ('-x', '-y', 'z')\n# Where the readings are fetched:\nX = 1\n")


class TestTurnSlowsDown(unittest.TestCase):
    def test_last_degrees_use_the_slow_power(self):
        loop = TestMotorLoop("test_turn_stops_at_the_angle")
        _, sim, driver = loop.make()
        motors = driver.motors
        powers = []
        real_set = motors.set
        def record(a, b):
            powers.append(max(abs(a), abs(b)))
            real_set(a, b)
        motors.set = record
        turned, reason = driver.turn(90)
        self.assertIsNone(reason)
        moving = [p for p in powers if p]
        self.assertEqual(moving[0], settings.TURN_SPEED)            # starts at full turning power
        self.assertEqual(moving[-1], settings.TURN_SLOW_SPEED)      # ends slow


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_training_data as mtd                         # noqa: E402


class TestTrainingDataLeakage(unittest.TestCase):
    """The LoRA training data (tests/make_training_data.py) must stay away from every test/dev row."""

    def test_a_near_copy_is_caught(self):
        protected = mtd.load_protected_rows()
        char, words, _, _ = mtd.nearest("spin around", protected)        # a real test row
        self.assertTrue(mtd.too_close(char, words))
        char, words, _, _ = mtd.nearest("ok clear the screen!", protected)
        self.assertTrue(mtd.too_close(char, words))

    def test_generated_examples_are_far_enough_and_valid(self):
        protected = mtd.load_protected_rows()
        kept, dropped = mtd.generate(150, seed=7, protected=protected)
        self.assertGreater(len(dropped), 0)                               # the check does drop some
        for r in kept:
            self.assertFalse(mtd.too_close(r["char"], r["words"]), r)
            self.assertTrue(r["answer"] == UNKNOWN or is_command(r["answer"]), r)

    def test_the_example_words_never_appear_in_test_rows(self):
        import csv, glob, re
        text = " ".join(row["message"].lower() for path in glob.glob(os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "commands*.csv")) for row in csv.DictReader(open(path, newline="")))
        for w in mtd.WORDS:
            self.assertIsNone(re.search(re.escape(w.lower()), text), w)


class TestEveryStopPhraseSkipsTheModel(unittest.TestCase):
    """Every stop phrase in the test/dev sets is caught by the keyword rules BEFORE the
    model, so a model mistake (a fine-tuned model read "stop right now!" as
    "turn: right") can never reach the motors."""

    class NoModel:
        def translate(self, message, every_token=False):
            raise AssertionError(f"the model was asked about a stop phrase: {message!r}")

    def test_stop_phrases(self):
        import csv, glob
        rows = []
        for path in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "commands*.csv"))):
            with open(path, newline="") as f:
                rows += [(os.path.basename(path), r["message"]) for r in csv.DictReader(f)
                         if r["expected"].strip().lower() == "stop"]
        self.assertGreaterEqual(len(rows), 5, rows)                      # the sets do have stop rows
        for path, message in rows:
            self.assertTrue(baseline.is_stop(message), (path, message))
            for args in (Args, RulesFirstArgs):                          # every mode
                decision = pet.understand(message, self.NoModel(), None, args, FakeClient(), now=0.0)
                self.assertEqual(decision.command, "stop", (path, message))


class TestChatReplies(unittest.TestCase):
    """Social messages get "text: <SHORT> ; face: <face>" from the keyword rules (2026-12-06).
    Display only: never the wheels, and never the model."""

    CASES = [  # (message, expected reply) -- written for these tests, not from any data set
        ("hey there buddy", "text: HI! ; face: happy"),
        ("good afternoon!", "text: HI! ; face: happy"),
        ("morning, pet", "text: MORNING! ; face: happy"),
        ("you're so smart", "text: THANKS! ; face: happy"),
        ("great work today", "text: THANKS! ; face: happy"),
        ("i am worried about tomorrow", "text: YOU GOT THIS ; face: happy"),
        ("I'm feeling down", "text: HUGS ; face: sad"),
        ("im sleepy", "text: REST UP ; face: sleepy"),
        ("I got an A in math", "text: YAY! ; face: happy"),
        ("we passed the inspection", "text: YAY! ; face: happy"),
    ]

    def test_each_category(self):
        for message, reply in self.CASES:
            self.assertEqual(baseline.translate(message), reply, message)

    def test_replies_are_display_only_and_end_on_the_face(self):
        for _, reply in self.CASES:
            actions, done = run_command(reply)
            self.assertEqual(done, DONE_REPLY)
            self.assertTrue(all(a.special is None for a in actions), reply)      # no wheels, no reports
            self.assertEqual([bool(a.frames) for a in actions], [True, False])    # text, then the face
            self.assertIsNotNone(actions[-1].new_mood)

    def test_commands_win_over_chat(self):
        self.assertEqual(baseline.translate("hey, drive forward"), "drive: forward")
        self.assertEqual(baseline.translate("good job, now spin"), "spin")
        self.assertEqual(baseline.translate("look tired"), "face: sleepy")       # not first person
        self.assertEqual(baseline.translate("how do you feel?"), "report_mood")  # a question, not a feeling
        self.assertEqual(baseline.translate("I got a cold"), UNKNOWN)             # not good news

    def test_stop_still_wins(self):
        for m in ["hey, stop!", "good morning, stop", "I'm tired, stop"]:
            self.assertEqual(baseline.translate(m), "stop", m)

    def test_the_demo_phrases_still_reach_the_model(self):
        for m in ["type HELLO", "yo put a smiley up", "you look like you need a nap"]:
            self.assertEqual(baseline.translate(m), UNKNOWN, m)

    def test_chat_never_touches_the_motors_or_the_model(self):
        class ExplodingMotors:
            def __getattr__(self, name):
                raise AssertionError(f"chat touched the motors ({name})")

        class NoModel:
            def translate(self, message, every_token=False):
                raise AssertionError(f"chat asked the model: {message!r}")

        class Screen:
            def draw(self, bits):
                pass
        args = type("A", (), {"rules_first": True, "llm": "qwen", "confidence": "product",
                              "low": 0.2, "high": 0.5})()
        p = pet.Pet(args, Screen(), hardware.FakeIMU([]), translator=NoModel(), rng=random.Random(1),
                    motors=ExplodingMotors())
        sent = []
        p.client = type("C", (), {"publish": lambda self, topic, msg, **k: sent.append(msg)})()
        from unittest import mock
        with mock.patch("time.sleep"):                                  # no real waiting for the text
            for message, _ in self.CASES:
                p.handle(message, time.monotonic())
        self.assertEqual(sum(1 for m in sent if m == DONE_REPLY), len(self.CASES))


class TestCelebrateAndYawn(unittest.TestCase):
    """Matrix-only touches (2026-12-06): a hop after good news, and a yawn when a command
    leaves the pet on the sleepy face. Both play AFTER the reply, never touch the motors,
    and the command's result (the face) shows first."""

    class Screen:
        def __init__(self):
            self.frames = []

        def draw(self, bits):
            self.frames.append(bits)

    class ExplodingMotors:
        def __getattr__(self, name):
            raise AssertionError(f"an animation touched the motors ({name})")

    def run_message(self, message, seconds=3.5):
        """Handle one message on a fake clock, then idle for `seconds`; returns (frames, replies)."""
        from unittest import mock
        args = type("A", (), {"rules_first": True, "llm": None})()
        screen = self.Screen()
        p = pet.Pet(args, screen, hardware.FakeIMU([]), translator=None, rng=random.Random(3),
                    motors=self.ExplodingMotors())
        pet.set_state(face="happy")
        sent = []
        p.client = type("C", (), {"publish": lambda self, topic, msg, **k: sent.append((topic, msg))})()
        clock = [1000.0]
        p.personality.last_message = clock[0]                       # no "long silence" greeting
        with mock.patch("pet.time.monotonic", lambda: clock[0]), mock.patch("time.sleep"):
            p.handle(message, clock[0])
            after_reply = len(screen.frames)
            while clock[0] < 1000.0 + seconds:
                clock[0] += 0.05
                p.idle()
        replies = [m for t, m in sent if t == pet.REPLY_TOPIC]
        return screen.frames, after_reply, replies

    def test_good_news_hops_after_the_face(self):
        from faces import frame_for
        frames, after_reply, replies = self.run_message("I passed my test!")
        self.assertEqual(replies, [DONE_REPLY])
        self.assertIn(frame_for("bounce:happy"), frames[after_reply:])     # the hop, after the reply

    def test_other_chat_replies_dont_hop(self):
        from faces import frame_for
        frames, _, _ = self.run_message("you're so cute")
        self.assertNotIn(frame_for("bounce:happy"), frames)

    def test_a_commanded_sleepy_face_shows_first_then_yawns(self):
        from faces import frame_for
        for message in ["face: sleepy", "I'm so tired"]:                   # a command, and chat REST UP
            frames, after_reply, replies = self.run_message(message)
            self.assertEqual(replies, [DONE_REPLY], message)
            first_face = next(f for f in frames if f in (frame_for("sleepy"), frame_for("yawn")))
            self.assertEqual(first_face, frame_for("sleepy"), message)      # the result first
            self.assertIn(frame_for("yawn"), frames[after_reply:], message)  # then the yawn
            self.assertEqual(frames[-1], frame_for("sleepy"), message)      # and it ends sleepy

    def test_other_faces_dont_yawn(self):
        from faces import frame_for
        frames, _, _ = self.run_message("face: sad")
        self.assertNotIn(frame_for("yawn"), frames)


class TestThinkingAnimation(unittest.TestCase):
    """While the model runs (it blocks the main loop for 3-8 s on the board), a small
    thread animates the thinking face (a turning ring the eyes follow). It must keep
    moving the whole time, stop before anything else is drawn, never delay the reply,
    and never touch the motors."""

    class Screen:
        def __init__(self):
            self.frames, self.lock_free = [], True

        def draw(self, bits):
            self.frames.append(bits)

    class SlowModel:
        def __init__(self, seconds, answer="face: sad"):
            self.seconds, self.answer = seconds, answer

        def translate(self, message, every_token=False):
            time.sleep(self.seconds)                            # like a model call on the board
            return self.answer, {"raw": [0.99], "decision": [0.99]}, self.seconds

    class ExplodingMotors:
        def __getattr__(self, name):
            raise AssertionError(f"the thinking animation touched the motors ({name})")

    def make_pet(self, model):
        args = type("A", (), {"rules_first": True, "llm": "qwen", "confidence": "product",
                              "low": 0.2, "high": 0.5})()
        screen = self.Screen()
        p = pet.Pet(args, screen, hardware.FakeIMU([]), translator=model, rng=random.Random(4),
                    motors=self.ExplodingMotors())
        sent = []
        p.client = type("C", (), {"publish": lambda self, topic, msg, **k: sent.append((topic, msg))})()
        return p, screen, sent

    def test_it_keeps_moving_while_the_model_runs_and_stops_after(self):
        from faces import THINKING_SPIN, frame_for
        spin = {frame_for(k) for k in THINKING_SPIN}
        p, screen, sent = self.make_pet(self.SlowModel(0.8))
        start = time.monotonic()
        p.handle("what do you reckon about that", start)        # no rule matches: the model runs
        took = time.monotonic() - start
        seen = [f for f in screen.frames if f in spin]
        self.assertGreaterEqual(len(set(seen)), 5)               # several different frames in 0.8 s
        self.assertLess(took, 0.8 + 3.5)                         # model + the 2 s answer hold, no extra
        last_spin = max(i for i, f in enumerate(screen.frames) if f in spin)
        self.assertEqual(screen.frames[last_spin + 1], frame_for("sad"))   # the answer comes right after
        self.assertFalse(p.thinking_running())                   # the thread has stopped
        frames_after = len(screen.frames)
        time.sleep(0.3)
        self.assertEqual(len(screen.frames), frames_after)       # and draws nothing more
        self.assertIn((pet.REPLY_TOPIC, DONE_REPLY), sent)

    def test_it_stops_when_the_model_fails(self):
        class Broken:
            def translate(self, message, every_token=False):
                time.sleep(0.3)
                raise RuntimeError("model crashed")
        p, screen, sent = self.make_pet(Broken())
        p.handle("what do you reckon about that", time.monotonic())
        self.assertFalse(p.thinking_running())

    def test_status_says_thinking_not_the_frame_name(self):
        p, screen, sent = self.make_pet(None)
        p.draw_key("thinking_3")
        self.assertEqual(pet.pet_state["showing"], "thinking")

    def test_the_old_face_is_kept(self):
        import faces
        self.assertEqual(len(faces.THINKING_V1), 8)
        self.assertEqual(faces.INTERNAL_FACES["thinking"], faces.INTERNAL_FACES["thinking_0"])
