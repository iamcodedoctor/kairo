"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os
import sys

from django.conf import settings
from django.core.wsgi import get_wsgi_application

from config.environment import env

os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    env(
        "DJANGO_SETTINGS_MODULE",
        default="config.settings.production",
    ),
)

application = get_wsgi_application()

# Only the serving process loads the WSGI application under Django's reloader.
if "runserver" in sys.argv[1:] and getattr(settings, "AUTO_WORKERS", False):
    from kairo.work.automatic import start

    start()
