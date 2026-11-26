"""Offline tests: whitelist, parser, multi-step, faces, grammar, baseline and
the pet's "Did you mean...?" logic. No network and no model file needed.

Run from the project folder:   python -m unittest discover tests -v
"""

import os
import sys
import unittest

# Let the tests import the pet's code from src/
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import baseline                                          # noqa: E402
import llm                                               # noqa: E402
import pet                                               # noqa: E402
from faces import FACES, face_frame                      # noqa: E402
from font import MATRIX_COLS, MATRIX_ROWS                # noqa: E402
from skills import (ARGUMENTS, DONE_REPLY, SKILLS, UNKNOWN,   # noqa: E402
                    is_command, parse_command, run_command)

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
        self.assertEqual(set(SKILLS), {"text", "face", "clear"})
        self.assertEqual(set(ARGUMENTS), set(SKILLS))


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
    def test_grammar_has_every_skill_and_face(self):
        grammar = llm.build_grammar()
        for skill in SKILLS:
            self.assertIn(f"cmd-{skill}", grammar)
        for face in FACES:
            self.assertIn(f'"{face}"', grammar)
        self.assertIn(f'"{UNKNOWN}"', grammar)

    def test_prompt_lists_every_skill_and_face(self):
        for word in list(SKILLS) + list(FACES):
            self.assertIn(word, llm.SYSTEM_PROMPT)

    def test_examples_are_valid_answers(self):
        for message, answer in llm.EXAMPLES:
            self.assertTrue(answer == UNKNOWN or is_command(answer), answer)

    def test_examples_are_not_test_rows(self):
        import csv
        here = os.path.dirname(os.path.abspath(__file__))
        test_messages = set()
        for name in ["commands.csv", "commands_hard.csv", "commands_dev.csv"]:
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
        self.assertIn('Did you mean "face: happy"?', decision.reply)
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


if __name__ == "__main__":
    unittest.main()
