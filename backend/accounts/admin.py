from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Faculty, Student, User


@admin.register(User)
class CampusUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("CampusIQ", {"fields": ("role", "phone", "must_change_password")}),)
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("role",)}),)
    list_display = ("username", "email", "role", "is_active")
    list_filter = ("role", "is_active")


admin.site.register(Student)
admin.site.register(Faculty)
