"""Audit Django admin changelist and CRUD pages."""
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'testing_Site.settings')
django.setup()

from django.contrib.auth import get_user_model
from django.contrib import admin
from django.test import Client, override_settings
from django.urls import reverse

from accounts.models import Customer, Trainer, TrainerAssignment, Goal

errors = []
results = []

ADMIN_MODELS = [
    'accounts.customer',
    'accounts.trainer',
    'accounts.trainerassignment',
    'accounts.subscriptionplan',
    'accounts.customersubscription',
    'accounts.payment',
    'accounts.workoutprogress',
    'accounts.goal',
    'accounts.resource',
    'accounts.notification',
    'accounts.trainermessage',
]

User = get_user_model()
admin_user = User.objects.filter(is_superuser=True).first()
if not admin_user:
    admin_user = User.objects.filter(is_staff=True).first()

if not admin_user:
    print('ERROR: No staff/superuser found for admin audit')
    sys.exit(1)

with override_settings(ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1']):
    client = Client()
    client.force_login(admin_user)

    for model_key in ADMIN_MODELS:
        app_label, model_name = model_key.split('.')
        changelist_url = reverse(f'admin:{app_label}_{model_name}_changelist')
        try:
            response = client.get(changelist_url)
            results.append((changelist_url, response.status_code))
            if response.status_code != 200:
                errors.append(f'CHANGELIST {changelist_url}: status {response.status_code}')
        except Exception as exc:
            errors.append(f'CHANGELIST {changelist_url}: {exc}')

        add_url = reverse(f'admin:{app_label}_{model_name}_add')
        try:
            response = client.get(add_url)
            results.append((add_url, response.status_code))
            if response.status_code != 200:
                errors.append(f'ADD {add_url}: status {response.status_code}')
        except Exception as exc:
            errors.append(f'ADD {add_url}: {exc}')

    # Edit first object for core models
    for model, app_label, model_name in [
        (Customer, 'accounts', 'customer'),
        (Trainer, 'accounts', 'trainer'),
        (TrainerAssignment, 'accounts', 'trainerassignment'),
    ]:
        obj = model.objects.first()
        if obj:
            change_url = reverse(f'admin:{app_label}_{model_name}_change', args=[obj.pk])
            try:
                response = client.get(change_url)
                results.append((change_url, response.status_code))
                if response.status_code != 200:
                    errors.append(f'CHANGE {change_url}: status {response.status_code}')
            except Exception as exc:
                errors.append(f'CHANGE {change_url}: {exc}')

    # Goal creation workflow
    customer_user = None
    for user in User.objects.select_related('profile').all():
        if hasattr(user, 'profile') and user.profile.role == 'customer' and hasattr(user.profile, 'customer'):
            customer_user = user
            break

    if customer_user:
        client.force_login(customer_user)
        before = Goal.objects.filter(customer=customer_user.profile.customer).count()
        response = client.post(
            reverse('goals_management'),
            {
                'action': 'create',
                'title': 'Audit Test Goal',
                'description': 'Created by admin audit script',
                'goal_type': 'strength',
                'target_value': '10',
                'unit': 'reps',
            },
            follow=False,
        )
        after = Goal.objects.filter(customer=customer_user.profile.customer).count()
        goal = Goal.objects.filter(customer=customer_user.profile.customer, title='Audit Test Goal').first()
        if response.status_code not in (302, 303) or after != before + 1 or not goal:
            errors.append(
                f'GOAL CREATE: status={response.status_code}, before={before}, after={after}, goal={bool(goal)}'
            )
        else:
            results.append(('goal:create', 200))
            goal.delete()
    else:
        errors.append('GOAL CREATE: no customer user available')

print('=== ADMIN AUDIT ===')
print(f'Admin user: {admin_user.username}')
print(f'Errors: {len(errors)}')
for err in errors:
    print('ERROR:', err)
if not errors:
    print('All admin pages and goal creation passed')
for url, status in results:
    print('OK' if status == 200 else 'CHECK', status, url)

sys.exit(1 if errors else 0)
