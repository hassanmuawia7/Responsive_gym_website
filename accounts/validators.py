"""
Shared validation utilities used by signup forms and admin-facing models.
Mirrors the validation standards applied in the admin panel (TrainerRegistration, Profile).
"""
import re

import phonenumbers
from django.contrib.auth.models import User
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator, validate_email

USERNAME_VALIDATOR = UnicodeUsernameValidator()
EMAIL_VALIDATOR = EmailValidator()

PASSWORD_MIN_LENGTH = 8
PASSWORD_SPECIAL_CHARS = r'!@#$%^&*(),.?":{}|<>_\-+=\[\]\\;/`~'

NAME_PATTERN = re.compile(r"^[a-zA-Z][a-zA-Z\s'\-]{0,49}$")


def validate_first_name(value):
    value = (value or '').strip()
    if not value:
        raise ValidationError('First name is required.')
    if not NAME_PATTERN.match(value):
        raise ValidationError(
            'First name may only contain letters, spaces, hyphens, and apostrophes.'
        )
    return value


def validate_last_name(value):
    value = (value or '').strip()
    if not value:
        raise ValidationError('Last name is required.')
    if not NAME_PATTERN.match(value):
        raise ValidationError(
            'Last name may only contain letters, spaces, hyphens, and apostrophes.'
        )
    return value


def validate_signup_username(value):
    value = (value or '').strip()
    if not value:
        raise ValidationError('Username is required.')
    try:
        USERNAME_VALIDATOR(value)
    except ValidationError as exc:
        raise ValidationError(
            'Username may only contain letters, numbers, and @/./+/-/_ characters.'
        ) from exc
    if len(value) < 3:
        raise ValidationError('Username must be at least 3 characters long.')
    if len(value) > 150:
        raise ValidationError('Username must be 150 characters or fewer.')
    if User.objects.filter(username__iexact=value).exists():
        raise ValidationError('This username is already taken. Please choose another.')
    return value


def validate_signup_email(value):
    value = (value or '').strip().lower()
    if not value:
        raise ValidationError('Email is required.')
    try:
        validate_email(value)
    except ValidationError as exc:
        raise ValidationError('Please enter a valid email address.') from exc
    if User.objects.filter(email__iexact=value).exists():
        raise ValidationError('This email is already registered. Please login or use a different email.')
    return value


def validate_password_strength(password):
    if not password:
        raise ValidationError('Password is required.')
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValidationError(f'Password must be at least {PASSWORD_MIN_LENGTH} characters long.')
    if not re.search(r'[A-Z]', password):
        raise ValidationError('Password must contain at least one uppercase letter.')
    if not re.search(r'[a-z]', password):
        raise ValidationError('Password must contain at least one lowercase letter.')
    if not re.search(r'\d', password):
        raise ValidationError('Password must contain at least one number.')
    if not re.search(f'[{re.escape(PASSWORD_SPECIAL_CHARS)}]', password):
        raise ValidationError(
            'Password must contain at least one special character '
            f'({PASSWORD_SPECIAL_CHARS}).'
        )
    return password


def validate_password_confirmation(password, password2):
    if password != password2:
        raise ValidationError('Passwords do not match.')
    return password2


def validate_phone_e164(value):
    """Validate and normalize phone numbers to E.164 format."""
    value = (value or '').strip()
    if not value:
        raise ValidationError('Phone number is required.')

    if not value.startswith('+'):
        raise ValidationError(
            'Phone number must include the international country code (e.g. +923001234567).'
        )

    try:
        parsed = phonenumbers.parse(value, None)
    except phonenumbers.NumberParseException:
        raise ValidationError(
            'Please enter a valid international phone number with country code.'
        )

    if not phonenumbers.is_valid_number(parsed):
        raise ValidationError(
            'Please enter a valid phone number for the selected country code.'
        )

    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def validate_trainer_address(value):
    value = (value or '').strip()
    if len(value) < 10:
        raise ValidationError('Please enter a complete address (at least 10 characters).')
    return value


def validate_trainer_registration_email(value):
    """Email validation for the admin-approval trainer registration flow."""
    value = (value or '').strip().lower()
    if not value:
        raise ValidationError('Email is required.')
    try:
        validate_email(value)
    except ValidationError as exc:
        raise ValidationError('Please enter a valid email address.') from exc
    return value
