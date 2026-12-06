import unittest
from unittest.mock import patch, MagicMock
from evaluation.email_report import _send, build_report, RECIPIENT


class EmailReportTests(unittest.TestCase):
    def test_report_contains_name_transcript_score_and_feedback(self):
        message = build_report("Adi\nDwibedi", [{"speaker":"agent","text":"Hello Rachel"},
            {"speaker":"consumer","text":"Hello Adi"}],
            {"consumer":{"name":"Rachel Carter"}},
            {"grading":{"score":85,"grade":"B","result":"pass"}, "overall_summary":"Good call"}, "trainer@example.com")
        self.assertEqual(message["To"], RECIPIENT)
        self.assertIn("Adi Dwibedi", message["Subject"])
        text = message.get_content()
        for expected in ("Hello Rachel", "Hello Adi", "Rachel Carter", "85/100", "Good call"):
            self.assertIn(expected, text)

    def test_missing_configuration_does_not_connect(self):
        with patch.dict("os.environ", {}, clear=True), patch("smtplib.SMTP") as smtp:
            self.assertEqual(_send("Adi", [], {}, {})["status"], "not_configured")
            smtp.assert_not_called()

    def test_smtp_success_and_failure_are_reported(self):
        settings = {"SMTP_HOST":"smtp.example.com", "SMTP_FROM":"trainer@example.com",
                    "SMTP_USERNAME":"trainer", "SMTP_PASSWORD":"test-only"}
        with patch.dict("os.environ", settings, clear=True), patch("smtplib.SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            self.assertEqual(_send("Adi", [], {}, {})["status"], "sent")
            smtp.starttls.assert_called_once()
            smtp.login.assert_called_once_with("trainer", "test-only")
            smtp.send_message.side_effect = OSError("connection lost")
            self.assertEqual(_send("Adi", [], {}, {})["status"], "failed")
