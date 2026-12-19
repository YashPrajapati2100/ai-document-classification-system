"""Sending e-mail over SMTP. Used for password-reset links only."""
import smtplib
from email.message import EmailMessage

from app import config


class MailNotConfigured(Exception):
    pass


def send_email(to, subject, body):
    if not config.SMTP_HOST:
        raise MailNotConfigured("SMTP_HOST is not set")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.SMTP_FROM, to, subject
    msg.set_content(body, cte="7bit")  # keeps links intact; quoted-printable would split them
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as smtp:
        if config.SMTP_STARTTLS:
            smtp.starttls()
        if config.SMTP_USER:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        smtp.send_message(msg)
