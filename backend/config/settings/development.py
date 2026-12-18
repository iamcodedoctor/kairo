from config.environment import env

from .base import *

DEBUG = env.bool("DJANGO_DEBUG", default=False)


# Do not write OAuth callback query strings to the development access log.
class SafeAccessLog:
    def filter(self, record):
        return "/mailbox/callback" not in record.getMessage()


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"no_callback": {"()": SafeAccessLog}},
    "handlers": {
        "server": {"class": "logging.StreamHandler", "filters": ["no_callback"]}
    },
    "loggers": {
        "django.server": {"handlers": ["server"], "propagate": False, "level": "INFO"}
    },
}

MAIL_TEST_OWNER = env("KAIRO_MAIL_TEST_OWNER", default="")
MAIL_TEST_DIR = ROOT_DIR / "secrets" / "mailbox-test"
EVAL_OWNER = env("KAIRO_EVAL_OWNER", default="")
SHADOW_OWNER = env("KAIRO_SHADOW_OWNER", default="")
