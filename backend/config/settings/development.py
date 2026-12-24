from config.environment import env

from .base import *

SIGNUP_ENABLED = env.bool("KAIRO_SIGNUP_ENABLED", default=True)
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
FOLLOWUP_TEST = env.bool("KAIRO_FOLLOWUP_TEST", default=False)

# The dedicated Gmail and evaluation launchers manage their own workers.
AUTO_WORKERS = env.bool("KAIRO_AUTO_WORKERS", default=True) and not (
    MAIL_TEST_OWNER or SHADOW_OWNER or EVAL_OWNER
)

if AUTO_WORKERS:
    # Gmail callbacks and automatic workers must never expose debug tracebacks.
    DEBUG = False

CLASSIFIER_FALLBACK = env.bool("KAIRO_CLASSIFIER_FALLBACK", default=False)
