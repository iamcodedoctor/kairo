from config.environment import env

from .base import *  # noqa: F403


DEBUG = env.bool("DJANGO_DEBUG", default=False)