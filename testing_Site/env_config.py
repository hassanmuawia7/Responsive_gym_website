"""
Environment configuration and validation for FitnessHub.

Loads variables from a `.env` file at the project root and exposes helpers
used by settings and management commands.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    EMAIL_USE_TLS=(bool, True),
    EMAIL_PORT=(int, 587),
    OTP_EXPIRY_MINUTES=(int, 5),
    OTP_MAX_ATTEMPTS=(int, 5),
    OTP_RESEND_COOLDOWN_SECONDS=(int, 60),
    OTP_MAX_RESENDS=(int, 3),
)

_ENV_FILE = BASE_DIR / '.env'
if _ENV_FILE.exists():
    environ.Env.read_env(_ENV_FILE)

# Legacy variable names kept for backward compatibility during migration.
_LEGACY_ENV_ALIASES = {
    'SECRET_KEY': 'DJANGO_SECRET_KEY',
    'DEBUG': 'DJANGO_DEBUG',
    'ALLOWED_HOSTS': 'DJANGO_ALLOWED_HOSTS',
}


def _resolve_env(name: str, *, default=None):
    """Read an env var, falling back to legacy DJANGO_* names when present."""
    value = os.environ.get(name)
    if value not in (None, ''):
        return value

    legacy_name = _LEGACY_ENV_ALIASES.get(name)
    if legacy_name:
        legacy_value = os.environ.get(legacy_name)
        if legacy_value not in (None, ''):
            return legacy_value

    return default


def env_bool(name: str, *, default: bool = False) -> bool:
    value = _resolve_env(name)
    if value is None:
        return default
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name: str, *, default: list[str] | None = None) -> list[str]:
    raw = _resolve_env(name)
    if raw is None:
        return list(default or [])
    return [item.strip() for item in raw.split(',') if item.strip()]


CRITICAL_ENV_VARS = ('SECRET_KEY',)
EMAIL_ENV_VARS = (
    'EMAIL_HOST',
    'EMAIL_HOST_USER',
    'EMAIL_HOST_PASSWORD',
    'DEFAULT_FROM_EMAIL',
)


def validate_environment(*, strict: bool = False) -> list[str]:
    """
    Validate required and recommended environment variables.

    Returns a list of human-readable issue messages. When ``strict`` is True,
    missing critical variables raise ImproperlyConfigured.
    """
    from django.core.exceptions import ImproperlyConfigured

    issues: list[str] = []

    secret_key = _resolve_env('SECRET_KEY')
    if not secret_key:
        message = (
            'SECRET_KEY is not set. Copy .env.example to .env and provide a '
            'unique secret key.'
        )
        issues.append(message)
        if strict:
            raise ImproperlyConfigured(message)

    debug = env_bool('DEBUG', default=False)
    if not debug and not secret_key:
        issues.append('SECRET_KEY is required when DEBUG=False.')

    email_password = _resolve_env('EMAIL_HOST_PASSWORD')
    email_user = _resolve_env('EMAIL_HOST_USER')
    if email_user and not email_password:
        issues.append(
            'EMAIL_HOST_USER is set but EMAIL_HOST_PASSWORD is missing. '
            'OTP and transactional email will fail until configured.'
        )
    elif email_password and not email_user:
        issues.append(
            'EMAIL_HOST_PASSWORD is set but EMAIL_HOST_USER is missing.'
        )
    elif not email_user and not email_password:
        issues.append(
            'Email credentials are not configured. OTP email sending will not work '
            'until EMAIL_HOST_USER and EMAIL_HOST_PASSWORD are set in .env.'
        )

    default_from_email = _resolve_env('DEFAULT_FROM_EMAIL')
    if email_user and not default_from_email:
        issues.append(
            'DEFAULT_FROM_EMAIL is not set. Using EMAIL_HOST_USER as the sender '
            'is recommended for deliverability.'
        )

    if strict:
        for issue in issues:
            if issue.startswith('SECRET_KEY'):
                raise ImproperlyConfigured(issue)

    return issues


def log_environment_warnings(logger: logging.Logger | None = None) -> list[str]:
    """Log validation warnings on startup without stopping the app."""
    active_logger = logger or logging.getLogger('testing_Site.env_config')
    issues = validate_environment(strict=False)

    for issue in issues:
        active_logger.warning('Environment configuration issue: %s', issue)

    if issues and 'runserver' in sys.argv:
        active_logger.warning(
            'Run `python manage.py check_env` to diagnose environment loading.'
        )

    return issues
