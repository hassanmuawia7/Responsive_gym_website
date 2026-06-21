"""Audit templates and dashboard page rendering."""
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'testing_Site.settings')
django.setup()

from django.contrib.auth.models import User
from django.template.loader import get_template
from django.test import Client, override_settings
from django.urls import reverse

errors = []
results = []

for path in sorted((BASE_DIR / 'templates').rglob('*.html')):
    rel = path.relative_to(BASE_DIR / 'templates').as_posix()
    try:
        get_template(rel)
    except Exception as exc:
        errors.append(f'TEMPLATE {rel}: {exc}')

customer_urls = [
    'customer_dashboard', 'customer_profile', 'subscription_details', 'subscription_plans',
    'payment_history', 'trainer_info', 'workout_progress', 'goals_management',
    'resources_downloads', 'notifications_list', 'customer_messages', 'change_password',
]
trainer_urls = [
    'trainer_dashboard', 'trainer_clients', 'trainer_sessions', 'trainer_schedule',
    'trainer_messages', 'trainer_progress', 'trainer_resources', 'trainer_reports', 'trainer_profile',
]

customer_user = None
trainer_user = None

with override_settings(ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1']):
    client = Client()

    for user in User.objects.select_related('profile').all():
        if not hasattr(user, 'profile'):
            continue
        if user.profile.role == 'customer' and hasattr(user.profile, 'customer') and not customer_user:
            customer_user = user
        if (
            user.profile.role == 'trainer'
            and hasattr(user.profile, 'trainer')
            and user.profile.trainer.is_verified
            and not trainer_user
        ):
            trainer_user = user

    if customer_user:
        client.force_login(customer_user)
        for name in customer_urls:
            try:
                response = client.get(reverse(name))
                results.append((f'customer:{name}', response.status_code))
                if response.status_code >= 400:
                    errors.append(f'CUSTOMER {name}: status {response.status_code}')
            except Exception as exc:
                errors.append(f'CUSTOMER {name}: {exc}')
    else:
        errors.append('SETUP: No customer user found in database')

    if trainer_user:
        client.force_login(trainer_user)
        for name in trainer_urls:
            try:
                response = client.get(reverse(name))
                results.append((f'trainer:{name}', response.status_code))
                if response.status_code >= 400:
                    errors.append(f'TRAINER {name}: status {response.status_code}')
            except Exception as exc:
                errors.append(f'TRAINER {name}: {exc}')
    else:
        errors.append('SETUP: No verified trainer user found in database')

print('=== TEMPLATE / RENDER AUDIT ===')
template_errors = [e for e in errors if e.startswith('TEMPLATE')]
page_errors = [e for e in errors if not e.startswith('TEMPLATE')]
print(f'Template errors: {len(template_errors)}')
print(f'Page/setup errors: {len(page_errors)}')
for err in errors:
    print('ERROR:', err)
if not errors:
    print('All templates compiled and tested pages returned OK')
print('Customer user:', customer_user.username if customer_user else 'NONE')
print('Trainer user:', trainer_user.username if trainer_user else 'NONE')
for item in results:
    print('OK' if item[1] == 200 else 'FAIL', item[0], item[1])

sys.exit(1 if errors else 0)
