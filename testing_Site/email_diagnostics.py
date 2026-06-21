"""
Email configuration diagnostics and SMTP testing helpers.
"""

from __future__ import annotations

import re
import smtplib
import ssl
from dataclasses import dataclass
from email.utils import parseaddr

from django.conf import settings
from django.core.mail import send_mail

from testing_Site.env_config import BASE_DIR, _ENV_FILE, _resolve_env


@dataclass
class EmailConfigReport:
    env_file_found: bool
    env_file_path: str
    email_backend: str
    email_host: str
    email_port: int
    email_use_tls: bool
    email_use_ssl: bool
    email_host_user: str
    email_host_password: str
    default_from_email: str
    password_loaded: bool
    password_length: int
    password_has_spaces: bool
    password_normalized_length: int
    looks_like_gmail_app_password: bool
    from_email_matches_user: bool
    from_email_address: str


def mask_secret(value: str | None) -> str:
    if not value:
        return '<empty>'
    if len(value) <= 4:
        return '****'
    return f'{value[:2]}...{value[-2:]} (length {len(value)})'


def mask_email(value: str | None) -> str:
    if not value:
        return '<not set>'
    local, _, domain = value.partition('@')
    if not domain:
        return mask_secret(value)
    if len(local) <= 2:
        masked_local = f'{local[0]}*'
    else:
        masked_local = f'{local[0]}...{local[-1]}'
    return f'{masked_local}@{domain}'


def normalize_gmail_app_password(password: str | None) -> str:
    """Gmail displays app passwords in groups; SMTP expects 16 chars without spaces."""
    if not password:
        return ''
    return password.replace(' ', '').strip()


def extract_email_address(value: str | None) -> str:
    if not value:
        return ''
    _, address = parseaddr(value)
    return address.strip().lower()


def looks_like_gmail_app_password(password: str | None) -> bool:
    normalized = normalize_gmail_app_password(password)
    return bool(re.fullmatch(r'[a-zA-Z0-9]{16}', normalized))


def get_email_config_report() -> EmailConfigReport:
    password = settings.EMAIL_HOST_PASSWORD or ''
    normalized = normalize_gmail_app_password(password)
    user = (settings.EMAIL_HOST_USER or '').strip()
    from_address = extract_email_address(settings.DEFAULT_FROM_EMAIL)

    return EmailConfigReport(
        env_file_found=_ENV_FILE.exists(),
        env_file_path=str(_ENV_FILE),
        email_backend=settings.EMAIL_BACKEND,
        email_host=settings.EMAIL_HOST,
        email_port=settings.EMAIL_PORT,
        email_use_tls=settings.EMAIL_USE_TLS,
        email_use_ssl=getattr(settings, 'EMAIL_USE_SSL', False),
        email_host_user=user,
        email_host_password=password,
        default_from_email=settings.DEFAULT_FROM_EMAIL,
        password_loaded=bool(password),
        password_length=len(password),
        password_has_spaces=' ' in password,
        password_normalized_length=len(normalized),
        looks_like_gmail_app_password=looks_like_gmail_app_password(password),
        from_email_matches_user=bool(user and from_address == user.lower()),
        from_email_address=from_address,
    )


def validate_email_configuration() -> list[str]:
    """Return actionable configuration issues."""
    report = get_email_config_report()
    issues: list[str] = []

    if not report.env_file_found:
        issues.append(
            f'.env file not found at {report.env_file_path}. '
            'Copy .env.example to .env and configure email credentials.'
        )

    if not report.email_host_user:
        issues.append(
            'EMAIL_HOST_USER is missing. Set your Gmail address in .env, e.g. '
            'EMAIL_HOST_USER=you@gmail.com'
        )

    if not report.password_loaded:
        issues.append(
            'EMAIL_HOST_PASSWORD is empty. Gmail requires an App Password when 2-Step '
            'Verification is enabled. Create one at '
            'https://myaccount.google.com/apppasswords and set EMAIL_HOST_PASSWORD in .env.'
        )
    elif not report.looks_like_gmail_app_password:
        issues.append(
            'EMAIL_HOST_PASSWORD does not look like a Gmail App Password (expected 16 '
            'characters after removing spaces). Do not use your normal Gmail login '
            'password. Generate an App Password at https://myaccount.google.com/apppasswords'
        )

    if report.password_has_spaces:
        issues.append(
            'EMAIL_HOST_PASSWORD contains spaces. Gmail App Passwords are shown in groups '
            'but must be stored without spaces in .env, e.g. EMAIL_HOST_PASSWORD=abcdefghijklmnop'
        )

    if report.email_host_user and report.from_email_address and not report.from_email_matches_user:
        issues.append(
            f'DEFAULT_FROM_EMAIL ({report.default_from_email}) does not match '
            f'EMAIL_HOST_USER ({report.email_host_user}). Gmail may reject mail when the '
            'sender address differs from the authenticated account. Set '
            'DEFAULT_FROM_EMAIL=Fitness Hub <your@gmail.com> using the same Gmail address.'
        )

    if report.email_use_tls and report.email_use_ssl:
        issues.append('EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be True. Use TLS on port 587.')

    if report.email_host == 'smtp.gmail.com' and report.email_port not in (587, 465):
        issues.append(
            f'EMAIL_PORT is {report.email_port}. Gmail typically uses 587 (STARTTLS) or 465 (SSL).'
        )

    return issues


def diagnose_smtp_error(exc: Exception) -> str:
    message = str(exc).strip()
    lowered = message.lower()

    if isinstance(exc, smtplib.SMTPAuthenticationError) or '535' in message:
        return (
            'Gmail rejected the username/password (SMTP 535).\n'
            'Likely causes:\n'
            '  1. Using your normal Gmail password instead of a 16-character App Password\n'
            '  2. App Password copied with spaces — remove all spaces in .env\n'
            '  3. 2-Step Verification not enabled on the Google account\n'
            '  4. EMAIL_HOST_USER does not match the account that owns the App Password\n'
            '  5. DEFAULT_FROM_EMAIL uses a different address than EMAIL_HOST_USER\n'
            'Fix: https://myaccount.google.com/apppasswords → create App Password → '
            'set EMAIL_HOST_PASSWORD=16charswithoutspaces in .env'
        )

    if '534' in message or 'application-specific password required' in lowered:
        return (
            'Gmail requires an App Password for SMTP. Enable 2-Step Verification, then create '
            'an App Password at https://myaccount.google.com/apppasswords'
        )

    if 'connection refused' in lowered or 'timed out' in lowered:
        return (
            f'Could not reach {settings.EMAIL_HOST}:{settings.EMAIL_PORT}. '
            'Check network/firewall settings and EMAIL_HOST/EMAIL_PORT values.'
        )

    if 'starttls' in lowered:
        return (
            'STARTTLS failed. For Gmail on port 587 set EMAIL_USE_TLS=True and '
            'EMAIL_USE_SSL=False.'
        )

    return f'SMTP error: {message or exc.__class__.__name__}'


def test_smtp_login() -> tuple[bool, str]:
    """Attempt a direct SMTP login and return success plus detail message."""
    issues = validate_email_configuration()
    critical = [issue for issue in issues if 'missing' in issue.lower() or 'empty' in issue.lower()]
    if critical:
        return False, 'Cannot test SMTP login:\n  - ' + '\n  - '.join(critical)

    password = normalize_gmail_app_password(settings.EMAIL_HOST_PASSWORD)
    server: smtplib.SMTP | None = None

    try:
        if getattr(settings, 'EMAIL_USE_SSL', False):
            context = ssl.create_default_context()
            server = smtplib.SMTP_SSL(
                settings.EMAIL_HOST,
                settings.EMAIL_PORT,
                timeout=20,
                context=context,
            )
        else:
            server = smtplib.SMTP(settings.EMAIL_HOST, settings.EMAIL_PORT, timeout=20)
            server.ehlo()
            if settings.EMAIL_USE_TLS:
                server.starttls(context=ssl.create_default_context())
                server.ehlo()

        server.login(settings.EMAIL_HOST_USER, password)
        return True, 'SMTP login succeeded.'
    except Exception as exc:
        return False, diagnose_smtp_error(exc)
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass


def send_test_email(recipient: str) -> tuple[bool, str]:
    """Send a test email through Django's mail backend."""
    issues = validate_email_configuration()
    critical = [issue for issue in issues if 'missing' in issue.lower() or 'empty' in issue.lower()]
    if critical:
        return False, 'Cannot send test email:\n  - ' + '\n  - '.join(critical)

    try:
        sent = send_mail(
            subject='[Fitness Hub] SMTP test email',
            message=(
                'This is a test email from Fitness Hub.\n\n'
                'If you received this message, Django SMTP configuration is working.'
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
            fail_silently=False,
        )
        if sent:
            return True, f'Test email sent to {recipient}.'
        return False, 'send_mail returned 0 — no message was sent.'
    except Exception as exc:
        return False, diagnose_smtp_error(exc)


def log_email_configuration_at_startup(logger) -> None:
    """Log masked email settings when Django starts."""
    report = get_email_config_report()

    logger.info('Email configuration loaded from .env: %s', 'yes' if report.env_file_found else 'no')
    logger.info('EMAIL_HOST_USER: %s', mask_email(report.email_host_user))
    logger.info(
        'EMAIL_HOST_PASSWORD: %s',
        'loaded' if report.password_loaded else 'EMPTY — OTP emails will fail',
    )
    logger.info('EMAIL_BACKEND: %s', report.email_backend)
    logger.info('EMAIL_HOST: %s', report.email_host)
    logger.info('EMAIL_PORT: %s', report.email_port)
    logger.info('EMAIL_USE_TLS: %s', report.email_use_tls)
    logger.info('DEFAULT_FROM_EMAIL: %s', report.default_from_email)

    for issue in validate_email_configuration():
        logger.warning('Email configuration issue: %s', issue)
