import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv()
SMTP_EMAIL = os.environ["SMTP_EMAIL"]
SMTP_APP_PASSWORD = os.environ["SMTP_APP_PASSWORD"]


def _validate_single_address(addr: str) -> None:
    """Exactly one plain address. Stops a crafted 'a@x.com,b@y.com' from turning our mailbox into a relay."""
    if (not addr or len(addr) > 254 or addr.count("@") != 1
            or any(ch in addr for ch in ("\r", "\n", ",", ";", "<", ">", " ", "\t"))):
        raise ValueError("Invalid recipient address")


def _send(to_email: str, subject: str, body: str):
    _validate_single_address(to_email)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = SMTP_EMAIL
    msg["To"] = to_email
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.send_message(msg)


def send_verification_email(to_email: str, code: str):
    _send(to_email, "Your Glyco verification code",
          f"Your Glyco verification code is: {code}\n\nThis code expires in 10 minutes. If you did not sign up, ignore this email.")


def send_login_code_email(to_email: str, code: str):
    _send(to_email, "Your Glyco login code",
          f"Your Glyco login code is: {code}\n\nThis code expires in 10 minutes. If you did not try to log in, someone may know your password: change it and ignore this email.")
