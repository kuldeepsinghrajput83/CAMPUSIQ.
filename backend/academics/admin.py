from django.contrib import admin

from . import models

for m in (models.Department, models.Branch, models.Course, models.Batch, models.Semester, models.Subject,
          models.GradingRule, models.FacultyAssignment, models.StudentEnrollment, models.Assessment, models.Result,
          models.SemesterResult, models.Backlog):
    admin.site.register(m)
