import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from fastapi import status

from app.common.configs.application import application_config
from app.common.configs.smtp import smtp_config
from app.infrastructure.smtp.exceptions import SendEmailError, TimeoutEmailError


def send_email(to_email: str, subject: str, body: str) -> None:
    if application_config.is_test:
        return

    envelope = EmailMessage()
    envelope["From"] = formataddr(
        (f"{application_config.PROJECT_NAME} support", smtp_config.SMTP_USER)
    )
    envelope["To"] = to_email
    envelope["Subject"] = subject
    envelope.add_alternative(body, "html")

    try:
        with smtplib.SMTP(
            host=smtp_config.SMTP_HOST,
            port=smtp_config.SMTP_PORT,
            timeout=smtp_config.SMTP_TIMEOUT,
        ) as server:
            server.starttls()
            server.login(
                user=smtp_config.SMTP_USER,
                password=smtp_config.SMTP_PASSWORD,
            )
            server.send_message(envelope)

    except smtplib.SMTPAuthenticationError as exc:
        raise SendEmailError(
            description="Failed to authenticate",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc
    except TimeoutError as exc:
        raise TimeoutEmailError(
            description="Failed to send due to timeout",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        ) from exc
    except smtplib.SMTPException as exc:
        raise SendEmailError(
            description="Failed to send email",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc
