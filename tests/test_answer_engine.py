import unittest

from services.answer_engine import generate_local_reply, match_faq, normalize_text, personalize


class AnswerEngineTests(unittest.TestCase):
    def test_normalize_text(self):
        self.assertEqual(normalize_text("  SALOM!!!  "), "salom")

    def test_first_reply_uses_profile_name(self):
        result = generate_local_reply(
            "Narx qancha?", first_name="Ali",
            first_reply_text="Salom, {name}!", is_first_message=True,
        )
        self.assertEqual(result["reply"], "Salom, Ali!")
        self.assertFalse(result["needs_approval"])

    def test_faq_answer_is_used(self):
        result = generate_local_reply(
            "Xizmat narxi qancha?",
            faq_items=[{"question": "Xizmat narxi", "answer": "Narx 100 ming so'm."}],
        )
        self.assertEqual(result["reply"], "Narx 100 ming so'm.")
        self.assertFalse(result["needs_approval"])

    def test_unknown_question_is_escalated(self):
        result = generate_local_reply("Menga murakkab savolga javob bering")
        self.assertTrue(result["needs_approval"])
        self.assertEqual(result["source"], "fallback")

    def test_personalize_without_name(self):
        self.assertEqual(personalize("Salom, {name}!  Rahmat.", None), "Salom, ! Rahmat.")


if __name__ == "__main__":
    unittest.main()
