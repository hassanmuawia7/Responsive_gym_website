from django.apps import AppConfig


class TestingSiteConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'testing_Site'
    verbose_name = 'Fitness Hub Site'

    def ready(self):
        import logging

        from testing_Site.email_diagnostics import log_email_configuration_at_startup
        from testing_Site.env_config import log_environment_warnings

        log_environment_warnings()
        log_email_configuration_at_startup(logging.getLogger('testing_Site.email'))
