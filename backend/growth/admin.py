from django.contrib import admin

from . import models

for m in (models.Skill, models.StudentSkill, models.Certification, models.StudentProject, models.Internship):
    admin.site.register(m)
