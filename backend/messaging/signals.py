from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from audit.models import Notification

from . import services


@receiver(post_save, sender=Notification, dispatch_uid="messaging_queue_email")
def queue_email(sender, instance, created, **kwargs):
    if not created:
        return
    row = services.queue_for_notification(instance)
    if row and getattr(settings, "EMAIL_SEND_SYNC", False):
        transaction.on_commit(lambda: services.send_sync_safely(row.id))
