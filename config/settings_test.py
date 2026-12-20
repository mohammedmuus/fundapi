"""Settings for running tests: one database only, so test data is visible to every query."""

from .settings import *  # noqa: F403

DATABASES.pop("replica", None)  # noqa: F405
DATABASE_ROUTERS = []
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
