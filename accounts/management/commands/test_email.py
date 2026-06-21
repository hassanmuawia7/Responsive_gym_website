from django.core.management.base import BaseCommand

from testing_Site.email_diagnostics import (
    get_email_config_report,
    mask_email,
    mask_secret,
    send_test_email,
    test_smtp_login,
    validate_email_configuration,
)


class Command(BaseCommand):
    help = (
        'Diagnose Gmail SMTP configuration: show loaded settings, test login, '
        'and send a test email.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--to',
            dest='recipient',
            help='Recipient for the test email (defaults to EMAIL_HOST_USER).',
        )
        parser.add_argument(
            '--login-only',
            action='store_true',
            help='Only test SMTP login; do not send an email.',
        )

    def handle(self, *args, **options):
        report = get_email_config_report()

        self.stdout.write(self.style.MIGRATE_HEADING('FitnessHub email diagnostics'))
        self.stdout.write('')

        self.stdout.write(self.style.MIGRATE_HEADING('Environment loading'))
        self.stdout.write(f'  .env path: {report.env_file_path}')
        self.stdout.write(
            f'  .env loaded: {self._yes_no(report.env_file_found)}'
        )
        self.stdout.write('')

        self.stdout.write(self.style.MIGRATE_HEADING('Loaded email configuration'))
        self.stdout.write(f'  EMAIL_BACKEND: {report.email_backend}')
        self.stdout.write(f'  EMAIL_HOST: {report.email_host}')
        self.stdout.write(f'  EMAIL_PORT: {report.email_port}')
        self.stdout.write(f'  EMAIL_USE_TLS: {report.email_use_tls}')
        self.stdout.write(f'  EMAIL_USE_SSL: {report.email_use_ssl}')
        self.stdout.write(f'  EMAIL_HOST_USER: {mask_email(report.email_host_user)}')
        self.stdout.write(
            f'  EMAIL_HOST_PASSWORD loaded: {self._yes_no(report.password_loaded)}'
        )
        self.stdout.write(
            f'  EMAIL_HOST_PASSWORD empty: {self._yes_no(not report.password_loaded)}'
        )
        if report.password_loaded:
            self.stdout.write(
                f'  EMAIL_HOST_PASSWORD (masked): {mask_secret(report.email_host_password)}'
            )
            self.stdout.write(
                f'  Looks like Gmail App Password: {self._yes_no(report.looks_like_gmail_app_password)}'
            )
            if report.password_has_spaces:
                self.stdout.write(self.style.WARNING(
                    '  Password had spaces in .env — settings now strip them automatically.'
                ))
        self.stdout.write(f'  DEFAULT_FROM_EMAIL: {report.default_from_email}')
        self.stdout.write(
            f'  DEFAULT_FROM_EMAIL matches EMAIL_HOST_USER: '
            f'{self._yes_no(report.from_email_matches_user)}'
        )
        if report.from_email_address:
            self.stdout.write(f'  Parsed sender address: {report.from_email_address}')
        self.stdout.write('')

        issues = validate_email_configuration()
        if issues:
            self.stdout.write(self.style.WARNING('Configuration issues:'))
            for issue in issues:
                self.stdout.write(f'  - {issue}')
            self.stdout.write('')

        self.stdout.write(self.style.MIGRATE_HEADING('SMTP login test'))
        login_ok, login_message = test_smtp_login()
        if login_ok:
            self.stdout.write(self.style.SUCCESS(f'  {login_message}'))
        else:
            self.stdout.write(self.style.ERROR(login_message))
            self.stdout.write('')
            self.stdout.write(self.style.ERROR('Exact fix required:'))
            self._print_fix_guidance(report, login_message)
            return 1

        if options['login_only']:
            self.stdout.write('')
            self.stdout.write(self.style.SUCCESS('Login-only check complete.'))
            return 0

        recipient = options['recipient'] or report.email_host_user
        if not recipient:
            self.stderr.write(self.style.ERROR(
                'No recipient specified and EMAIL_HOST_USER is empty. Use --to=user@gmail.com'
            ))
            return 1

        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING('Test email send'))
        send_ok, send_message = send_test_email(recipient)
        if send_ok:
            self.stdout.write(self.style.SUCCESS(f'  {send_message}'))
            self.stdout.write('')
            self.stdout.write(self.style.SUCCESS('Email diagnostics passed.'))
            return 0

        self.stdout.write(self.style.ERROR(send_message))
        self.stdout.write('')
        self.stdout.write(self.style.ERROR('Exact fix required:'))
        self._print_fix_guidance(report, send_message)
        return 1

    def _yes_no(self, value: bool) -> str:
        return 'yes' if value else 'no'

    def _print_fix_guidance(self, report, message: str):
        if not report.env_file_found:
            self.stdout.write('  1. Copy .env.example to .env in the project root.')
        if not report.email_host_user:
            self.stdout.write('  2. Set EMAIL_HOST_USER to your Gmail address in .env.')
        if not report.password_loaded:
            self.stdout.write(
                '  3. Set EMAIL_HOST_PASSWORD to a Gmail App Password (not your login password).'
            )
        elif not report.looks_like_gmail_app_password:
            self.stdout.write(
                '  3. Replace EMAIL_HOST_PASSWORD with a 16-character Gmail App Password.'
            )
        if report.password_has_spaces:
            self.stdout.write(
                '  4. Remove spaces from EMAIL_HOST_PASSWORD in .env '
                '(e.g. abcdefghijklmnop).'
            )
        if report.email_host_user and not report.from_email_matches_user:
            self.stdout.write(
                f'  5. Set DEFAULT_FROM_EMAIL=Fitness Hub <{report.email_host_user}>'
            )
        if '535' in message:
            self.stdout.write(
                '  6. Create a new App Password: https://myaccount.google.com/apppasswords'
            )
            self.stdout.write(
                '     Ensure 2-Step Verification is enabled on the Google account.'
            )
