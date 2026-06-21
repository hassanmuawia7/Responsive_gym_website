# FitnessHub

A Django-based gym management platform for customers, personal trainers, and administrators. FitnessHub supports OTP-verified signup, subscription billing, trainer assignment, resource sharing, progress tracking, goals, messaging, and notifications — with strict data isolation between users.

## Overview

FitnessHub is a full-stack web application built with Django 5.2. It provides three isolated role-based areas:

- **Customers** — subscribe to plans, track progress, set goals, message trainers, and access shared resources.
- **Trainers** — manage assigned clients, schedule sessions, upload resources, and track client progress.
- **Administrators** — manage users, assign trainers, oversee subscriptions, payments, and platform content.

The platform enforces ownership rules so customers and trainers only see data they are permitted to access.

## Features

### Customer Features

- Dashboard with subscription, goals, progress, and notification summaries
- Profile management (fitness data, photo, password, account deletion)
- Subscription plans, payment simulation, payment history, invoice download
- Assigned trainer profile, session requests, workout plan requests
- Workout progress logging with charts (weight, BMI, sessions)
- Goal creation, progress updates, pause/resume/cancel
- Resource library with preview and download (scoped to assigned trainer)
- Notifications inbox
- Two-way messaging with assigned trainer

### Trainer Features

- Dashboard with client, session, and progress overview
- Client list with search and detail views
- Session scheduling with customer notifications
- Session status management and notes
- Progress tracking with trainer notes on client entries
- Resource upload and sharing with assigned clients only
- Messaging to assigned clients
- Profile and reports

### Admin Features

- Customer, trainer, and trainer-assignment management
- Trainer approval workflow
- Bulk and individual trainer assignment
- Subscription plan and customer subscription management
- Payment records
- Resource sharing to customers
- Admin messaging between customers and trainers
- Workout progress, goals, notifications, and message oversight

## Authentication System

- **OTP verification** — Customers and trainers verify email via 6-digit OTP during signup.
- **Login via username or email** — `EmailOrUsernameBackend` accepts either identifier with password.
- **Role-based redirects** — Customers → customer dashboard, trainers → trainer dashboard, staff → Django admin.
- **Trainer approval** — Unverified trainers cannot access the trainer dashboard until approved in admin.

## Trainer Assignment Workflow

```
Customer signs up → subscribes to plan with trainer support
    → Admin assigns trainer (or auto-assigned on premium subscription)
        → Trainer manages assigned customers
            → Trainer uploads resources / schedules sessions
                → Customer sees trainer content and notifications
```

Trainer assignment is stored in `TrainerAssignment` with `is_active` flag. All trainer–customer interactions validate this relationship.

## Resource Sharing Workflow

```
Trainer uploads resource
    → ResourceShare records created for assigned clients
        → Customer sees resource only if shared OR platform-wide public (admin, no trainer)
            → Premium resources require active premium subscription
```

Customers never see another trainer's resources unless explicitly shared.

## Subscription System

- Multiple `SubscriptionPlan` tiers with feature flags (videos, meal plans, trainer support, premium content, etc.)
- `CustomerSubscription` with start/end dates, auto-renew, and expiry tracking
- Simulated payment flow with success/failure paths and email notifications
- Subscription history and plan upgrade/downgrade

## Payment System

- Simulated card payment during subscription checkout
- `Payment` records with transaction IDs and status (completed, failed, pending, refunded)
- Payment history page with statistics
- Text invoice download per subscription

## Progress Tracking

- Customers log daily weight, BMI, sessions attended, and notes
- Charts render historical data (Chart.js)
- Trainers add notes to client progress entries
- All progress querysets filter by `customer` or trainer assignment

## Goal Management

- Customers create goals with type, target value, unit, and target date
- Progress percentage and completion detection
- Status management: active, paused, completed, cancelled
- Completion triggers customer notification

## Messaging System

- `TrainerMessage` model for trainer ↔ customer communication
- Customers compose messages from the messages page
- Trainers send messages from the trainer dashboard
- Read/unread tracking and message detail view
- Admin can send messages between parties

## Notifications

- In-app notifications for subscriptions, sessions, messages, payments, goals, progress, and trainer events
- Unread counts in customer sidebar
- Mark-as-read support

## Technology Stack

| Layer | Technology |
|-------|------------|
| Backend | Django 5.2, Python 3 |
| Database | SQLite (default), configurable via `DATABASE_URL` |
| Auth | Django auth + custom email/username backend |
| Email | SMTP (Gmail-compatible) via `django-environ` |
| Frontend | Bootstrap 5, Font Awesome, Chart.js |
| Config | `.env` file with `django-environ` |

## Installation

### Prerequisites

- Python 3.10+
- pip
- Git

### Steps

```bash
git clone <repository-url>
cd Responsive_gym_web

python -m venv venv
# Windows
venv\Scripts\activate
# macOS/Linux
source venv/bin/activate

pip install -r requirements.txt

cp .env.example .env
# Edit .env with your SECRET_KEY and email credentials

python manage.py migrate
python manage.py createsuperuser
```

## Environment Variables

Copy `.env.example` to `.env` and configure:

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Django secret key |
| `DEBUG` | No | `True` for development |
| `ALLOWED_HOSTS` | No | Comma-separated hosts |
| `DATABASE_URL` | No | Defaults to SQLite |
| `EMAIL_HOST_USER` | For OTP | SMTP username |
| `EMAIL_HOST_PASSWORD` | For OTP | SMTP password / app password |
| `DEFAULT_FROM_EMAIL` | Recommended | Sender address |
| `OTP_EXPIRY_MINUTES` | No | Default 5 |
| `OTP_MAX_RESENDS` | No | Default 3 |

Validate configuration:

```bash
python manage.py check_env
python manage.py test_email your@email.com
```

## Running Locally

```bash
python manage.py runserver
```

| URL | Purpose |
|-----|---------|
| http://127.0.0.1:8000/ | Landing page |
| http://127.0.0.1:8000/accounts/login/ | Login |
| http://127.0.0.1:8000/accounts/sign-up/customer/ | Customer signup |
| http://127.0.0.1:8000/admin/ | Admin panel |

### Verification scripts (maintainers)

```bash
python manage.py check
python scripts/verify_project.py
```

## Project Structure

```
Responsive_gym_web/
├── accounts/                 # Main Django app
│   ├── models.py             # User profiles, subscriptions, sessions, resources
│   ├── views.py              # Auth, signup, OTP
│   ├── dashboard_views.py    # Customer dashboard views
│   ├── trainer_dashboard_views.py
│   ├── admin.py              # Django admin customizations
│   ├── access_control.py     # Data isolation helpers
│   ├── backends.py           # Email/username auth backend
│   └── management/commands/  # check_env, test_email
├── testing_Site/             # Django project settings
├── templates/                # HTML templates
├── static/                   # CSS, JS
├── scripts/                  # Verification scripts
├── screenshots/              # Documentation screenshots
├── requirements.txt
├── .env.example
└── manage.py
```

## Security Features

- Login required on all dashboard views
- Role checks (`customer` / `trainer`) on every dashboard endpoint
- `trainer_can_access_customer()` before trainer actions on clients
- `customer_can_access_resource()` before resource preview/download
- `ResourceShare` model for explicit resource grants
- CSRF protection on all forms
- OTP rate limiting and resend cooldown
- Staff-only admin and email test utilities

## Data Isolation Rules

| Data | Customer sees | Trainer sees | Admin sees |
|------|---------------|--------------|------------|
| Progress | Own only | Assigned clients | All |
| Goals | Own only | Assigned clients | All |
| Messages | Own only | Sent/received with assigned clients | All |
| Resources | Shared + platform public | Own uploads | All |
| Sessions | Own with assigned trainer | Own scheduled sessions | All |
| Subscriptions | Own only | Client subscription status | All |

Unsafe `Resource.objects.filter(is_public=True)` without trainer scoping was removed. Public resources are limited to admin-owned (`trainer IS NULL`).

## Future Improvements

- PDF invoice generation
- Real payment gateway integration (Stripe, JazzCash, etc.)
- Customer self-service session booking with calendar UI
- Email notifications for all message events
- Trainer weekly schedule model
- API layer (DRF) for mobile app
- Automated test suite with pytest-django
- Production deployment guide (Gunicorn, Nginx, PostgreSQL)

## Screenshots

Capture the following screenshots and save them to the `screenshots/` folder.

### Landing Page

![Landing Page](screenshots/landing-page.png)

### Customer Dashboard

![Customer Dashboard](screenshots/customer-dashboard.png)

### Customer Progress

![Customer Progress](screenshots/customer-progress.png)

### Customer Goals

![Customer Goals](screenshots/customer-goals.png)

### Customer Resources

![Customer Resources](screenshots/customer-resources.png)

### Trainer Dashboard

![Trainer Dashboard](screenshots/trainer-dashboard.png)

### Trainer Schedule Session

![Trainer Schedule](screenshots/trainer-schedule.png)

### Trainer Progress Tracking

![Trainer Progress](screenshots/trainer-progress.png)

### Admin Dashboard

![Admin Dashboard](screenshots/admin-dashboard.png)

### Trainer Assignment

![Trainer Assignment](screenshots/trainer-assignment.png)

### Subscription Management

![Subscription](screenshots/subscription-management.png)

### Payment System

![Payments](screenshots/payment-system.png)

---

## License

Academic / project use. Update as needed for your institution or deployment.
