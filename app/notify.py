import os
import smtplib
from email.message import EmailMessage

import httpx


def _build(inq: dict):
    total = inq.get("total") or 0
    subject = f"New inquiry from {inq['name']}" + (f" - Rs {total:,.0f}" if total else "")
    body = "\n".join([
        f"Name:    {inq['name']}",
        f"Phone:   {inq['phone']}",
        f"Email:   {inq.get('email') or '-'}",
        f"Order:   {inq['product']}",
        f"Total:   Rs {total:,.2f}" if total else "Total:   -",
        f"Message: {inq.get('message') or '-'}",
        f"Time:    {inq.get('received_at', '-')}",
    ])
    return subject, body


def _send_resend(api_key: str, to: str, subject: str, body: str, reply_to: str | None) -> bool:
    """Send over HTTPS (port 443), which antivirus/firewalls rarely block."""
    payload = {
        "from": os.getenv("RESEND_FROM", "Dairy Farm <onboarding@resend.dev>"),
        "to": [to], "subject": subject, "text": body,
    }
    if reply_to:
        payload["reply_to"] = reply_to
    try:
        r = httpx.post("https://api.resend.com/emails", json=payload, timeout=20,
                       headers={"Authorization": f"Bearer {api_key}"})
        if r.status_code < 300:
            print("Email notification sent via Resend")
            return True
        print("Resend failed:", r.status_code, r.text)
    except Exception as exc:  # noqa: BLE001
        print("Resend failed:", exc)
    return False


def _send_smtp(user: str, password: str, to: str, subject: str, body: str,
               reply_to: str | None) -> bool:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)

    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    first = int(os.getenv("SMTP_PORT", "465"))
    last_error = None
    for port in [first] + [p for p in (465, 587) if p != first]:
        try:
            if port == 465:
                server = smtplib.SMTP_SSL(host, port, timeout=20)
            else:
                server = smtplib.SMTP(host, port, timeout=20)
                server.starttls()
            with server:
                server.login(user, password)
                server.send_message(msg)
            print(f"Email notification sent via port {port}")
            return True
        except smtplib.SMTPAuthenticationError:
            print("Email notification failed: Gmail rejected the login. Use a 16-character "
                  "App Password (not your normal password).")
            return False
        except Exception as exc:  # noqa: BLE001
            last_error = f"port {port}: {exc}"
            print("Email attempt failed -", last_error)
    print("Email notification failed on all ports. Last error:", last_error)
    return False


def _send_whatsapp(phone: str, apikey: str, subject: str, body: str) -> bool:
    """Free WhatsApp message through CallMeBot (HTTPS, port 443)."""
    try:
        r = httpx.get("https://api.callmebot.com/whatsapp.php", timeout=30,
                      params={"phone": phone, "apikey": apikey, "text": f"{subject}\n\n{body}"})
        if r.status_code < 300:
            print("WhatsApp notification sent")
            return True
        print("WhatsApp failed:", r.status_code, r.text[:200])
    except Exception as exc:  # noqa: BLE001
        print("WhatsApp failed:", exc)
    return False


def _send_formsubmit(to: str, inq: dict, subject: str) -> bool:
    """Email with NO password or API key, via formsubmit.co (HTTPS).
    The first message makes FormSubmit email `to` an activation link; click it once."""
    total = inq.get("total") or 0
    payload = {
        "_subject": subject, "_template": "table", "_captcha": "false",
        "Name": inq["name"], "Phone": inq["phone"],
        "Customer email": inq.get("email") or "-",
        "Order": inq["product"], "Total": f"Rs {total:,.2f}" if total else "-",
        "Message": inq.get("message") or "-", "Time": inq.get("received_at", "-"),
    }
    if inq.get("email"):
        payload["_replyto"] = inq["email"]
    try:
        r = httpx.post(f"https://formsubmit.co/ajax/{to}", json=payload, timeout=30,
                       headers={"Accept": "application/json",
                                "Origin": "https://formsubmit.co",
                                "Referer": "https://formsubmit.co/"})
        print("FormSubmit response:", r.status_code, r.text[:200])
        return r.status_code < 300
    except Exception as exc:  # noqa: BLE001
        print("FormSubmit failed:", exc)
    return False


def send_inquiry_email(inq: dict) -> None:
    """Notify the owner about a new inquiry (WhatsApp and/or email, whichever is
    configured). Never raises: a notification problem must not break the order."""
    to = os.getenv("NOTIFY_EMAIL", "rahuulkuumar620@gmail.com")
    subject, body = _build(inq)
    reply_to = inq.get("email")

    wa_phone, wa_key = os.getenv("WHATSAPP_PHONE"), os.getenv("WHATSAPP_APIKEY")
    if wa_phone and wa_key:
        _send_whatsapp(wa_phone, wa_key, subject, body)

    api_key = os.getenv("RESEND_API_KEY")
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD")
    if api_key or (user and password):
        if api_key and _send_resend(api_key, to, subject, body, reply_to):
            return
        if user and password:
            _send_smtp(user, password, to, subject, body, reply_to)
        else:
            return  # notifications turned off