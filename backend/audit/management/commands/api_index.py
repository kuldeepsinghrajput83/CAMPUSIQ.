"""Print every /api/v1/ route with its HTTP methods as a Markdown table (used to build the handover docs)."""
import re

from django.core.management.base import BaseCommand
from django.urls import get_resolver


def walk(patterns, prefix=""):
    for p in patterns:
        if hasattr(p, "url_patterns"):
            yield from walk(p.url_patterns, prefix + str(p.pattern))
            continue
        path = prefix + str(p.pattern)
        cb = p.callback
        if hasattr(cb, "actions"):
            methods = sorted(m.upper() for m in cb.actions)
        elif hasattr(cb, "view_class"):
            vc = cb.view_class
            methods = sorted(m.upper() for m in vc.http_method_names if m not in ("options", "head", "trace") and hasattr(vc, m))
        else:
            methods = []
        yield path, methods


def clean(path):
    path = re.sub(r"\\\.\(\?P<format>\[a-z0-9\]\+\)/\?\$$", "", path)
    path = path.replace("(?P<pk>[^/.]+)", "{id}").replace("<int:pk>", "{id}").replace("^", "").replace("$", "")
    return path


class Command(BaseCommand):
    help = "List API endpoints as Markdown"

    def add_arguments(self, parser):
        parser.add_argument("--prefix", default="api/v1/")

    def handle(self, *a, prefix="api/v1/", **kw):
        rows = {}
        for path, methods in walk(get_resolver().url_patterns):
            path = clean(path)
            if "format" in path or "(?P" in path or not path.endswith("/") or not path.startswith(prefix) or path == "api/v1/":
                continue
            rows.setdefault("/" + path, set()).update(methods)
        self.stdout.write("| Endpoint | Methods |\n|---|---|")
        for path in sorted(rows):
            if rows[path]:
                self.stdout.write(f"| `{path}` | {', '.join(sorted(rows[path]))} |")
