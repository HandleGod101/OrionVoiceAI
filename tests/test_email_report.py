import unittest
from unittest.mock import patch, MagicMock
from evaluation.email_report import _send, build_report, RECIPIENTS


class EmailReportTests(unittest.TestCase):
    def test_report_contains_name_transcript_score_and_feedback(self):
        message = build_report("Adi\nDwibedi", [{"speaker":"agent","text":"Hello Rachel"},
            {"speaker":"consumer","text":"Hello Adi"}],
            {"consumer":{"name":"Rachel Carter"}},
            {"grading":{"score":85,"grade":"B","result":"pass"}, "overall_summary":"Good call"}, "trainer@example.com")
        self.assertEqual(message["To"], ", ".join(RECIPIENTS))
        self.assertEqual(RECIPIENTS, ("oriontest48@gmail.com", "Edlovallo@gmail.com"))
        self.assertIn("Adi Dwibedi", message["Subject"])
        text = message.get_body(preferencelist=("plain",)).get_content()
        for expected in ("Hello Rachel", "Hello Adi", "Rachel Carter", "85 / 100", "Good call"):
            self.assertIn(expected, text)

    def test_html_is_readable_and_escapes_transcript(self):
        message = build_report("<Adi>", [{"speaker":"agent","text":"<script>alert(1)</script>"}],
            {}, {"grading":{"score":80,"grade":"B","result":"pass"},
                 "compliance":{"mini_miranda":{"status":"pass","points":10,"max_points":10,"reason":"Disclosure given"}},
                 "improvements":["Ask for payment"]}, "trainer@example.com")
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("80 / 100", html)
        self.assertIn("Mini miranda", html)
        self.assertIn("Full conversation", html)
        self.assertIn("Call Evaluation Summary", html)
        self.assertIn("Where the points were lost", html)
        self.assertIn('<th scope="col"', html)
        self.assertLess(html.index("Where the points were lost"), html.index("Full conversation"))
        self.assertIn("Ask for payment", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;Adi&gt;", html)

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
            self.assertEqual(smtp.send_message.call_args.kwargs["to_addrs"], list(RECIPIENTS))
            smtp.starttls.assert_called_once()
            smtp.login.assert_called_once_with("trainer", "test-only")
            smtp.send_message.side_effect = OSError("connection lost")
            self.assertEqual(_send("Adi", [], {}, {})["status"], "failed")
