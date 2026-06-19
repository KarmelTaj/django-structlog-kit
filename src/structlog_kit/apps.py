from django.apps import AppConfig


class StructlogKitConfig(AppConfig):
    name = "structlog_kit"
    verbose_name = "Structured Logging Kit"

    def ready(self) -> None:
        # Zero-config path: ensure structlog is configured even if the project
        # did not call build_logging_config() to populate settings.LOGGING.
        from .config import configure_structlog
        configure_structlog()
