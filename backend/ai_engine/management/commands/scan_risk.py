from django.core.management.base import BaseCommand

from ai_engine.services import scan_all


class Command(BaseCommand):
    help = "Re-score every active student and alert faculty/admin on new HIGH-risk students (run daily from cron/worker)."

    def handle(self, *args, **opts):
        self.stdout.write(str(scan_all()))
