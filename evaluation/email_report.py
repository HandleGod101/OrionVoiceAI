"""Email completed training reports using server-side SMTP configuration."""
import asyncio
import logging
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from html import escape

RECIPIENTS = ("oriontest48@gmail.com", "Edlovallo@gmail.com")
log = logging.getLogger(__name__)


def build_report(collector_name, turns, scenario, result, sender):
    name = " ".join(collector_name.split()) or "Unnamed collector"
    consumer = scenario.get("consumer", {}).get("name", scenario.get("name", "Consumer"))
    grade = result.get("grading", {})
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(RECIPIENTS)
    message["Subject"] = f"Orion evaluation — {name} — {grade.get('score', 'Unavailable')}/100"
    def label(value):
        return str(value).replace("_", " ").capitalize()

    def number(value):
        return f"{value:g}" if isinstance(value, (int, float)) else str(value if value is not None else "—")

    def safe(value):
        return escape(str(value)).replace("\n", "<br>")

    text = []
    html = []

    def heading(value):
        text.extend(["", value.upper(), ""])
        html.append(f'<h2 style="font-size:19px;margin:28px 0 12px;color:#172033">{safe(value)}</h2>')

    def paragraph(value):
        if not value: return
        text.extend([str(value), ""])
        html.append(f'<p style="margin:8px 0 14px;line-height:1.6">{safe(value)}</p>')

    def evidence(items):
        for item in items or []:
            quote = f'{item.get("turn_id", "")}: “{item.get("quote", "")}”'
            text.extend([quote, ""])
            html.append(f'<blockquote style="margin:8px 0 16px;padding:8px 12px;border-left:3px solid #cbd5e1;color:#475569">{safe(quote)}</blockquote>')

    colour = {"A":"#1d4ed8","B":"#15803d","C":"#854d0e","D":"#c2410c","F":"#b91c1c"}.get(grade.get("grade"), "#475569")
    score = f'{number(grade.get("score"))} / 100'
    verdict = f'{grade.get("grade", "—")} · {label(grade.get("result", "Unavailable"))}'
    paragraph(f"Collector: {name}")
    paragraph(f"Consumer: {consumer}")
    paragraph(f'Completed: {datetime.now(timezone.utc).strftime("%B %d, %Y at %H:%M UTC")}')
    text.extend([f"Score: {score}", f"Grade: {verdict}", ""])
    html.append(f'<div style="padding:22px;background:#f1f5f9;border-left:6px solid {colour};border-radius:8px"><div style="font-size:36px;font-weight:bold;color:{colour}">{safe(score)}</div><div style="font-size:20px;margin-top:6px;color:{colour}">{safe(verdict)}</div></div>')
    for reason in grade.get("auto_fail_reasons", []):
        paragraph(f"Automatic fail: {reason}")
    heading("Call summary")
    paragraph(result.get("overall_summary"))
    outcome = result.get("outcome", {})
    if outcome:
        paragraph(f'Outcome: {label(outcome.get("status", ""))}')
        paragraph(outcome.get("reason"))
        evidence(outcome.get("evidence"))

    for section, title in (("compliance", "Compliance"), ("performance", "Collection performance")):
        totals = grade.get("sections", {}).get(section, {})
        suffix = f' — {number(totals["earned"])}/{number(totals["available"])} points' if "earned" in totals else ""
        heading(title + suffix)
        html.append('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">')
        for key, item in result.get(section, {}).items():
            status = label(item.get("status", ""))
            points = f'{number(item.get("points"))}/{number(item.get("max_points"))}'
            title_line = f"{label(key)} — {points} · {status}"
            text.extend([title_line, item.get("reason", ""), ""])
            html.append(f'<tr><td style="padding:14px 0;border-bottom:1px solid #e2e8f0"><strong>{safe(label(key))}</strong><br><span style="color:#475569">{safe(points)} points · {safe(status)}</span><p style="margin:8px 0;line-height:1.5">{safe(item.get("reason", ""))}</p>')
            evidence(item.get("evidence"))
            for key, component in item.get("components", {}).items():
                paragraph(f'{label(key)}: {label(component.get("status", ""))} — {component.get("reason", "")}')
                evidence(component.get("evidence"))
            html.append('</td></tr>')
        html.append('</table>')

    for key, title in (("strengths","Strengths"), ("improvements","Areas to improve")):
        if result.get(key):
            heading(title)
            for item in result[key]: paragraph("• " + str(item))
    for key, title in (("mistakes","Mistakes and better wording"), ("missed_opportunities","Missed opportunities"), ("training_recommendations","Recommended practice")):
        if result.get(key):
            heading(title)
            for item in result[key]:
                paragraph(item.get("issue") or item.get("area"))
                if item.get("alternative"): paragraph("Try saying: " + item["alternative"])
                paragraph(item.get("practice"))
                evidence(item.get("evidence"))

    heading("Full conversation")
    for turn in turns:
        agent = turn.get("speaker") == "agent"
        speaker = f"{name} · Collector" if agent else f"{consumer} · Consumer"
        text.extend([speaker + ":", turn.get("text", ""), ""])
        background = "#eff6ff" if agent else "#f8fafc"
        html.append(f'<div style="padding:14px 16px;margin:10px 0;background:{background};border:1px solid #e2e8f0;border-radius:8px"><strong style="font-size:13px;color:#334155">{safe(speaker)}</strong><p style="margin:6px 0 0;line-height:1.6">{safe(turn.get("text", ""))}</p></div>')
    message.set_content("\n".join(text))
    message.add_alternative(
        '<!doctype html><html><body style="margin:0;background:#f1f5f9;font-family:Arial,Helvetica,sans-serif;color:#172033">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:24px 12px">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:720px;background:white;border:1px solid #e2e8f0"><tr><td style="padding:28px">'
        '<p style="font-size:12px;letter-spacing:2px;color:#64748b">ORION VOICE TRAINING</p>'
        '<h1 style="font-size:26px;margin:8px 0 20px">Call evaluation</h1>'
        + "".join(html) + '</td></tr></table></td></tr></table></body></html>',
        subtype="html")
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
            refused = smtp.send_message(message, to_addrs=list(RECIPIENTS))
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
        return {"status": "sent", "message": f"Email accepted by the mail server for {', '.join(RECIPIENTS)}."}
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
