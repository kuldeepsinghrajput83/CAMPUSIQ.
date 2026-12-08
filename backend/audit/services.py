from .models import AuditLog, Notification


def log_action(actor, action, entity_type="", entity_id="", metadata=None, request=None):
    ip = request.META.get("REMOTE_ADDR") if request is not None else None  # XFF is spoofable; not trusted
    AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None, action=action, entity_type=entity_type,
        entity_id=str(entity_id), ip_address=ip or None, metadata=metadata or {},
    )


def notify(recipient, title, message, level="INFO"):
    return Notification.objects.create(recipient=recipient, title=title[:140], message=message[:1000], level=level)


def notify_many(recipients, title, message, level="INFO"):
    Notification.objects.bulk_create(
        [Notification(recipient=r, title=title[:140], message=message[:1000], level=level) for r in recipients]
    )
