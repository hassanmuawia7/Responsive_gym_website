"""End-to-end tests for progress logging and session scheduling."""
import os
import sys
from datetime import timedelta
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'testing_Site.settings')
django.setup()

import json

from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Customer, Session, Trainer, TrainerAssignment, WorkoutProgress, Notification
from accounts.access_control import trainer_can_access_customer

errors = []
User = get_user_model()

customer_user = None
trainer_user = None
customer = None
trainer = None
assignment = None

for user in User.objects.select_related('profile').all():
    if not hasattr(user, 'profile'):
        continue
    if user.profile.role == 'customer' and hasattr(user.profile, 'customer') and not customer_user:
        customer_user = user
        customer = user.profile.customer

best_trainer = None
best_assignment_count = -1
for user in User.objects.select_related('profile').all():
    if not hasattr(user, 'profile'):
        continue
    if user.profile.role != 'trainer' or not hasattr(user.profile, 'trainer'):
        continue
    t = user.profile.trainer
    if not t.is_verified:
        continue
    count = TrainerAssignment.objects.filter(trainer=t, is_active=True).count()
    if count > best_assignment_count:
        best_assignment_count = count
        best_trainer = t
        trainer_user = user
        trainer = t

if best_trainer:
    assignment = TrainerAssignment.objects.filter(trainer=trainer, is_active=True).select_related('customer').first()

if not customer_user or not trainer_user:
    print('ERROR: Need both customer and verified trainer users')
    sys.exit(1)

with override_settings(ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1']):
    client = Client()

    # --- Customer progress flow ---
    client.force_login(customer_user)
    before_progress = WorkoutProgress.objects.filter(customer=customer).count()
    today = timezone.now().date().isoformat()
    WorkoutProgress.objects.filter(customer=customer, date=today).delete()
    response = client.post(
        reverse('workout_progress'),
        {
            'date': today,
            'weight': '72.5',
            'bmi': '23.1',
            'sessions_attended': '2',
            'customer_notes': 'Audit progress entry',
        },
        follow=True,
    )
    after_progress = WorkoutProgress.objects.filter(customer=customer).count()
    entry = WorkoutProgress.objects.filter(
        customer=customer,
        date=today,
        customer_notes='Audit progress entry',
    ).first()

    if response.status_code != 200 or not entry:
        errors.append(
            f'PROGRESS CREATE: status={response.status_code}, entry_found={bool(entry)}'
        )

    # Isolation: progress must belong to logged-in customer
    other_customer = Customer.objects.exclude(id=customer.id).first()
    if other_customer and entry:
        leaked = WorkoutProgress.objects.filter(id=entry.id, customer=other_customer).exists()
        if leaked:
            errors.append('PROGRESS ISOLATION: entry visible to wrong customer')

    page = client.get(reverse('workout_progress'))
    if page.status_code != 200 or b'Audit progress entry' not in page.content:
        errors.append('PROGRESS DISPLAY: entry not shown on page')

    # --- Trainer schedule flow ---
    if not assignment:
        errors.append('SESSION SCHEDULE: no active trainer assignment found for test trainer')
    else:
        assigned_customer = assignment.customer
        client.force_login(trainer_user)
        before_sessions = Session.objects.filter(trainer=trainer, customer=assigned_customer).count()
        session_date = (timezone.now().date() + timedelta(days=2)).isoformat()
        response = client.post(
            reverse('trainer_schedule'),
            {
                'customer_id': assigned_customer.id,
                'session_date': session_date,
                'session_time': '10:30',
                'session_type': 'personal',
                'duration_minutes': '60',
                'notes': 'Audit scheduled session',
            },
            follow=True,
        )
        after_sessions = Session.objects.filter(trainer=trainer, customer=assigned_customer).count()
        session = Session.objects.filter(
            trainer=trainer,
            customer=assigned_customer,
            notes='Audit scheduled session',
        ).first()
        notified = Notification.objects.filter(
            customer=assigned_customer,
            notification_type='session',
            message__icontains=session_date,
        ).exists()

        if response.status_code != 200 or after_sessions != before_sessions + 1 or not session:
            errors.append(
                f'SESSION CREATE: status={response.status_code}, before={before_sessions}, after={after_sessions}'
            )
        if not notified:
            errors.append('SESSION NOTIFY: customer notification not created')

        schedule_page = client.get(reverse('trainer_schedule'))
        if schedule_page.status_code != 200 or b'Audit scheduled session' not in schedule_page.content:
            errors.append('SESSION DISPLAY: session not on trainer schedule page')

        client.force_login(customer_user)
        if assigned_customer.id == customer.id:
            trainer_page = client.get(reverse('trainer_info'))
            if trainer_page.status_code != 200:
                errors.append(f'CUSTOMER SESSION VIEW: trainer_info status {trainer_page.status_code}')

        # Trainer progress notes flow (only if trainer is assigned to progress customer)
        notes_customer = customer
        if entry and trainer_can_access_customer(trainer, notes_customer):
            client.force_login(trainer_user)
            response = client.post(
                reverse('update_progress_notes', args=[entry.id]),
                data=json.dumps({'notes': 'Great consistency this week!'}),
                content_type='application/json',
            )
            entry.refresh_from_db()
            if response.status_code != 200 or not response.json().get('success'):
                errors.append(f'TRAINER NOTES: failed {response.content}')
            elif entry.trainer_notes != 'Great consistency this week!':
                errors.append('TRAINER NOTES: not persisted')

            client.force_login(customer_user)
            progress_page = client.get(reverse('workout_progress'))
            if b'Great consistency this week!' not in progress_page.content:
                errors.append('TRAINER NOTES DISPLAY: customer cannot see trainer notes')

        # Cleanup test session
        if session:
            session.delete()

    # Cleanup test progress entry
    if entry:
        entry.delete()

print('=== PROGRESS & SESSION AUDIT ===')
print(f'Customer: {customer_user.username}')
print(f'Trainer: {trainer_user.username}')
print(f'Assignment: {"yes" if assignment else "no"}')
for err in errors:
    print('ERROR:', err)
if not errors:
    print('All progress and session flows passed')

sys.exit(1 if errors else 0)
