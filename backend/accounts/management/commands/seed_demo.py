"""Alias for seed_iist so both `manage.py seed_iist` and `manage.py seed_demo` work."""
from .seed_iist import Command  # noqa: F401
