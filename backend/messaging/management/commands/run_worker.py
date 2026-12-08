"""Single background worker: delivers email every WORKER_EMAIL_INTERVAL s; runs daily jobs (risk scan, low-attendance alerts)."""
import logging
import os
import time

from django.core.management.base import BaseCommand

log = logging.getLogger("campusiq.worker")


class Command(BaseCommand):
    help = "Run the background worker loop (email outbox + daily jobs)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run every job once and exit")

    def handle(self, *args, once=False, **opts):
        from ai_engine.services import scan_all
        from messaging.services import queue_low_attendance_alerts, send_pending

        email_every = int(os.environ.get("WORKER_EMAIL_INTERVAL", "30"))
        jobs_every = int(os.environ.get("WORKER_DAILY_JOBS_INTERVAL", "86400"))
        last_jobs = 0.0
        while True:
            now = time.monotonic()
            if now - last_jobs >= jobs_every or once:
                for name, fn in (("risk_scan", scan_all), ("low_attendance", queue_low_attendance_alerts)):
                    try:
                        log.info("job %s -> %s", name, fn())
                    except Exception:
                        log.exception("job %s failed", name)
                last_jobs = now
            try:
                log.info("email -> %s", send_pending())
            except Exception:
                log.exception("email delivery failed")
            if once:
                return
            time.sleep(email_every)
