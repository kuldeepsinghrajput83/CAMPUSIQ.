from django.contrib import admin

from . import models

for m in (models.ClassSession, models.AttendanceRecord, models.AttendanceCorrection):
    admin.site.register(m)
