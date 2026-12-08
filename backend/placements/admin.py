from django.contrib import admin

from . import models

for m in (models.Company, models.PlacementDrive, models.PlacementApplication):
    admin.site.register(m)
