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


def send_verification_email(to_email: str, code: str):
    _validate_single_address(to_email)
    msg = EmailMessage()
    msg["Subject"] = "Your Verification Code"
    msg["From"] = SMTP_EMAIL
    msg["To"] = to_email
    msg.set_content(f"Your verification code is: {code}\n\nThis code expires in 10 minutes.")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.send_message(msg)
