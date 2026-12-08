from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from ai_engine import readiness, risk


class Command(BaseCommand):
    help = "Train the risk and readiness models from current data (skips a model when data is insufficient)."

    def add_arguments(self, parser):
        parser.add_argument("--algorithm", choices=["logistic", "forest"], default=None)

    def handle(self, *args, algorithm=None, **opts):
        for name, fn in (("RISK", lambda: risk.train(algorithm)), ("READINESS", lambda: readiness.train(algorithm or "logistic"))):
            try:
                m = fn()
                self.stdout.write(self.style.SUCCESS(f"{name} v{m.version} ({m.algorithm}) trained on {m.n_samples} samples: {m.metrics}"))
            except ValidationError as e:
                self.stdout.write(self.style.WARNING(f"{name}: skipped — {e.detail}"))
