import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv()
SMTP_EMAIL = os.environ["SMTP_EMAIL"]
SMTP_APP_PASSWORD = os.environ["SMTP_APP_PASSWORD"]

def send_verification_email(to_email: str, code: str):
    msg = EmailMessage()
    msg["Subject"] = "Your Verification Code"
    msg["From"] = SMTP_EMAIL
    msg["To"] = to_email
    msg.set_content(f"Your verification code is: {code}\n\nThis code expires in 10 minutes.")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.send_message(msg)

