from .config import build_logging_config, configure_structlog

__all__ = ["build_logging_config", "configure_structlog"]
__version__ = "0.1.0"

default_app_config = "structlog_kit.apps.StructlogKitConfig"  # harmless on Django 4.2/5.x
