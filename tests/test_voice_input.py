"""Voice transcript handling must not trigger, duplicate, or overwrite paid queries."""
import ast
import unittest
from pathlib import Path
from voice_input import voice_draft, should_submit_voice


class VoiceInput(unittest.TestCase):
    def test_valid_draft_and_replay(self):
        payload = {"id": "abc-1", "transcript": "  What was today's revenue?  "}
        self.assertEqual(voice_draft(payload, None), ("abc-1", "What was today's revenue?"))
        self.assertIsNone(voice_draft(payload, "abc-1"))

    def test_invalid_or_oversize_drafts_are_ignored(self):
        for payload in [None, [], {}, {"id":"a", "transcript":123},
                        {"id":"a", "transcript":" "},
                        {"id":"a", "transcript":"x"*601},
                        {"id":"invalid id", "transcript":"test"}]:
            self.assertIsNone(voice_draft(payload, None))

    def test_malayalam_and_text_limit(self):
        text = "ഇന്നത്തെ വരുമാനം എത്രയാണ്?"
        self.assertEqual(voice_draft({"id":"a", "transcript":text}, None), ("a", text))
        self.assertEqual(voice_draft({"id":"b", "transcript":"x"*600}, None), ("b", "x"*600))

    def test_auto_submit_requires_fresh_event_consent_and_opt_in(self):
        event={"id":"abc-1","transcript":"Revenue?","mode":"conversation"}
        draft=voice_draft(event,None)
        self.assertTrue(should_submit_voice(event,draft,True,True))
        self.assertFalse(should_submit_voice(event,draft,False,True))
        self.assertFalse(should_submit_voice(event,draft,True,False))
        self.assertFalse(should_submit_voice(event,None,True,True))
        self.assertFalse(should_submit_voice({**event,"mode":"draft"},draft,True,True))
        self.assertFalse(should_submit_voice({"id":"abc-1"},draft,True,True))

    def test_paid_ask_stays_behind_explicit_submit_or_opt_in(self):
        app = Path(__file__).resolve().parents[1] / "ai_ui.py"
        tree = ast.parse(app.read_text())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute) and n.func.attr == "ask"]
        self.assertEqual(len(calls), 1)
        guards = [n for n in ast.walk(tree) if isinstance(n, ast.If)
                  and ast.unparse(n.test) == "consent and (submit or voice_submit)"]
        self.assertTrue(any(calls[0] in ast.walk(n) for n in guards))
