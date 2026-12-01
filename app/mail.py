"""Send the 4-digit password reset code. The code is not written to the log."""

import smtplib
from email.message import EmailMessage

from .config import SMTP_FROM, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_USER


class MailNotReady(Exception):
    """Raised when the mail server settings are missing."""


def send_reset_code(address: str, code: str) -> None:
    if not SMTP_HOST or not SMTP_FROM:
        raise MailNotReady("Password reset email is not set up yet.")

    message = EmailMessage()
    message["Subject"] = "Your Moderno Konsepto password code"
    message["From"] = SMTP_FROM
    message["To"] = address
    message.set_content(
        "Your password reset code is "
        f"{code}.\n\n"
        "It expires in 15 minutes. If you did not ask to reset your password, you can ignore this email."
    )

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as smtp:
        smtp.starttls()
        if SMTP_USER:
            smtp.login(SMTP_USER, SMTP_PASSWORD)
        smtp.send_message(message)
