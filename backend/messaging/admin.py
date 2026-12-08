from django.contrib import admin

from .models import EmailOutbox

admin.site.register(EmailOutbox)
