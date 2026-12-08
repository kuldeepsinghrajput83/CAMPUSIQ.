from datetime import date

from rest_framework.exceptions import ValidationError


def get_int(request, name):
    raw = request.query_params.get(name)
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValidationError({name: "Must be an integer."})


def get_date(request, name):
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValidationError({name: "Use YYYY-MM-DD."})


def get_bool(raw):
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def fnum(value, places=2):
    return None if value is None else round(float(value), places)
