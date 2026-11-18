from django.contrib import admin

from . import models

for m in [getattr(models, n) for n in dir(models)]:
    if isinstance(m, type) and issubclass(m, models.models.Model) and m.__module__ == models.__name__ and not m._meta.abstract:
        admin.site.register(m)
