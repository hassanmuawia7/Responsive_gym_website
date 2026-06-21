from django.conf import settings
from django.core.management.base import BaseCommand

from testing_Site.env_config import (
    BASE_DIR,
    EMAIL_ENV_VARS,
    _ENV_FILE,
    _resolve_env,
    env_bool,
    env_list,
    validate_environment,
)


class Command(BaseCommand):
    help = 'Verify environment variable loading and highlight configuration issues.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--strict',
            action='store_true',
            help='Exit with a non-zero status when critical variables are missing.',
        )
        parser.add_argument(
            '--show-values',
            action='store_true',
            help='Print loaded values with secrets masked.',
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING('FitnessHub environment check'))
        self.stdout.write(f'Project root: {BASE_DIR}')
        self.stdout.write(f'Env file: {_ENV_FILE} ({self._status(_ENV_FILE.exists())})')
        self.stdout.write('')

        issues = validate_environment(strict=options['strict'])
        if issues:
            self.stdout.write(self.style.WARNING('Issues found:'))
            for issue in issues:
                self.stdout.write(f'  - {issue}')
        else:
            self.stdout.write(self.style.SUCCESS('No configuration issues detected.'))

        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING('Loaded settings'))

        if options['show_values']:
            self._print_value('SECRET_KEY', _resolve_env('SECRET_KEY'), secret=True)
            self._print_value('DEBUG', env_bool('DEBUG', default=settings.DEBUG))
            self._print_value('ALLOWED_HOSTS', env_list('ALLOWED_HOSTS', default=settings.ALLOWED_HOSTS))
            self._print_value('DATABASE_URL', self._database_summary(), secret=True)
            self._print_value('EMAIL_BACKEND', settings.EMAIL_BACKEND)
            for name in EMAIL_ENV_VARS:
                value = _resolve_env(name, default=getattr(settings, name, ''))
                self._print_value(name, value, secret=name.endswith('PASSWORD'))
            self._print_value('OTP_EXPIRY_MINUTES', settings.OTP_EXPIRY_MINUTES)
            self._print_value('OTP_MAX_ATTEMPTS', settings.OTP_MAX_ATTEMPTS)
            self._print_value('OTP_RESEND_COOLDOWN_SECONDS', settings.OTP_RESEND_COOLDOWN_SECONDS)
            self._print_value('OTP_MAX_RESENDS', settings.OTP_MAX_RESENDS)
        else:
            self.stdout.write('Use --show-values to display masked configuration details.')

        self.stdout.write('')
        if issues and options['strict']:
            self.stderr.write(self.style.ERROR('Environment validation failed.'))
            return 1

        self.stdout.write(self.style.SUCCESS('Environment check complete.'))
        return 0

    def _status(self, present: bool) -> str:
        return 'found' if present else 'missing'

    def _mask_secret(self, value: str | None) -> str:
        if not value:
            return '<not set>'
        if len(value) <= 4:
            return '****'
        return f'{value[:2]}...{value[-2:]} (length {len(value)})'

    def _print_value(self, name: str, value, *, secret: bool = False):
        if secret:
            display = self._mask_secret(value)
        elif isinstance(value, list):
            display = ', '.join(value) if value else '<not set>'
        else:
            display = value if value not in (None, '') else '<not set>'
        self.stdout.write(f'  {name}: {display}')

    def _database_summary(self) -> str:
        database = settings.DATABASES.get('default', {})
        engine = database.get('ENGINE', '')
        name = database.get('NAME', '')
        return f'{engine} -> {name}'
