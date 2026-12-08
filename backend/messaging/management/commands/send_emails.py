import time

from django.core.management.base import BaseCommand

from messaging.services import send_pending


class Command(BaseCommand):
    help = "Deliver pending emails from the outbox (use --loop for a long-running worker)."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--interval", type=int, default=30)

    def handle(self, *args, loop=False, interval=30, **opts):
        while True:
            self.stdout.write(str(send_pending()))
            if not loop:
                return
            time.sleep(interval)
