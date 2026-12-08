from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from rest_framework.response import Response
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    if isinstance(exc, ProtectedError):
        return Response({"detail": "Cannot delete: record is referenced by other data."}, status=409)
    if isinstance(exc, DjangoValidationError):
        return Response({"detail": exc.messages}, status=400)
    if isinstance(exc, IntegrityError):
        return Response({"detail": "Conflicting or duplicate data."}, status=409)
    return exception_handler(exc, context)
