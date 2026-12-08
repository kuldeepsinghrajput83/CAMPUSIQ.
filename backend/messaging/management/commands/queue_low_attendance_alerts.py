from django.core.management.base import BaseCommand

from messaging.services import queue_low_attendance_alerts


class Command(BaseCommand):
    help = "Create low-attendance notifications (emailed per EMAIL_NOTIFY_KINDS)."

    def handle(self, *args, **opts):
        self.stdout.write(f"alerts created: {queue_low_attendance_alerts()}")
