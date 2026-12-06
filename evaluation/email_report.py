"""Email completed training reports using server-side SMTP configuration."""
import asyncio
import json
import logging
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage

RECIPIENT = "adwibedi14@gmail.com"
log = logging.getLogger(__name__)


def build_report(collector_name, turns, scenario, result, sender):
    name = " ".join(collector_name.split()) or "Unnamed collector"
    consumer = scenario.get("consumer", {}).get("name", scenario.get("name", "Consumer"))
    grade = result.get("grading", {})
    message = EmailMessage()
    message["From"] = sender
    message["To"] = RECIPIENT
    message["Subject"] = f"Orion evaluation — {name} — {grade.get('score', 'Unavailable')}/100"
    lines = [
        f"Collector: {name}",
        f"Scenario: {consumer}",
        f"Completed (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"Score: {grade.get('score', 'Unavailable')}/100",
        f"Grade: {grade.get('grade', 'Unavailable')}",
        f"Result: {grade.get('result', 'Unavailable')}",
        "", "TRANSCRIPT", "",
    ]
    for turn in turns:
        speaker = name if turn.get("speaker") == "agent" else consumer
        lines.extend([f"{speaker}:", turn.get("text", ""), ""])
    lines.extend(["EVALUATION RESULTS", ""])
    # Include every criterion, explanation, evidence quote, and coaching field.
    lines.append(json.dumps(result, ensure_ascii=False, indent=2))
    message.set_content("\n".join(lines))
    return message


def _send(collector_name, turns, scenario, result):
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    if not host or not sender or not username or not password:
        return {"status": "not_configured", "message": "Email not sent: configure SMTP settings on the server."}
    stage = "configuration"
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        message = build_report(collector_name, turns, scenario, result, sender)
        context = ssl.create_default_context()
        stage = "connection"
        if port == 465:
            connection = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            connection = smtplib.SMTP(host, port, timeout=15)
        with connection as smtp:
            if port != 465:
                stage = "TLS"
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
            stage = "authentication"
            smtp.login(username, password)
            stage = "sending"
            refused = smtp.send_message(message)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
        return {"status": "sent", "message": f"Email accepted by the mail server for {RECIPIENT}."}
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        # Log only structured diagnostics; provider responses may contain user data.
        code = getattr(exc, "smtp_code", None)
        log.warning("Evaluation email failed: stage=%s error=%s smtp_code=%s",
                    stage, type(exc).__name__, code)
        if isinstance(exc, smtplib.SMTPAuthenticationError):
            detail = "The mail server rejected the login. Check the SMTP username and app password."
        elif isinstance(exc, smtplib.SMTPServerDisconnected):
            detail = f"The mail server disconnected during {stage}. Check SMTP settings and try again."
        elif isinstance(exc, ssl.SSLCertVerificationError):
            detail = "The SMTP TLS certificate could not be verified. Check the server's certificate trust store."
        else:
            detail = f"Email failed during {stage}. Check SMTP settings and the server log."
        return {"status": "failed", "message": "Your evaluation is still available on this page. " + detail}



async def send_evaluation_email(collector_name, turns, scenario, result):
    return await asyncio.to_thread(_send, collector_name, turns, scenario, result)
