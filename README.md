# Sports Ground Booking

A Django web app where people book indoor and outdoor sports grounds, and venue owners manage their grounds and bookings.

## Features

- Accounts with email verification and password reset
- Venues and grounds with indoor/outdoor and sport filters
- Hourly availability, booking and cancellation, with no double booking (row locks plus a PostgreSQL exclusion constraint)
- Online payment with Khalti, verified on the server
- Owner dashboard with revenue, bookings and CSV export
- Background jobs: unpaid bookings expire, plus email notifications and booking reminders

## Tech stack

Django, PostgreSQL, Celery, Redis, Docker Compose, Gunicorn, WhiteNoise

## Run locally

```bash
cp .env.example .env        # then fill in the values
docker compose up --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

Open http://localhost:8000. Every setting is explained by the variable names in `.env.example`. Use Khalti's sandbox key for testing.

## Email and reminders

To receive real emails (verification, password reset, notifications and booking reminders), **put your own email account details in `.env`**:

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USE_TLS=True
SMTP_USER=youraddress@gmail.com
SMTP_PASSWORD=your-app-password
DEFAULT_FROM_EMAIL=Sports Ground <youraddress@gmail.com>
```

Then run `docker compose up -d --force-recreate web worker beat`. Reminders are sent by the Celery worker and scheduler, so both must be running.

Without `SMTP_HOST`, emails are not delivered. They are printed in the worker log: `docker compose logs worker`.

## Tests

```bash
docker compose exec web python manage.py test
```

## Production

Uses `docker-compose.prod.yml` and a `.env` based on `.env.prod.example`, with `DEBUG=False`, HTTPS, the live Khalti key and a real SMTP service.

## Status

In development. Production deployment is in progress.
