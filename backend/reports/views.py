import re

from django.http import HttpResponse
from rest_framework.generics import get_object_or_404
from rest_framework.views import APIView

from accounts.access import assigned_students_qs
from accounts.permissions import IsStudent
from audit.services import log_action
from growth.permissions import IsFacultyOrAdmin

from . import pdf

BUILDERS = {"transcript": pdf.transcript_pdf, "resume": pdf.resume_pdf}


def pdf_response(kind, student, request):
    content = BUILDERS[kind](student)
    log_action(request.user, f"REPORT_{kind.upper()}", "Student", student.id, request=request)
    safe = re.sub(r"[^A-Za-z0-9_-]", "", student.enrollment_no) or "student"
    resp = HttpResponse(content, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{kind}_{safe}.pdf"'
    resp["Cache-Control"] = "no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


class MyReportView(APIView):
    permission_classes = [IsStudent]
    kind = None

    def get(self, request):
        return pdf_response(self.kind, request.user.student_profile, request)


class StudentReportView(APIView):
    permission_classes = [IsFacultyOrAdmin]
    kind = None

    def get(self, request, pk):
        return pdf_response(self.kind, get_object_or_404(assigned_students_qs(request.user), pk=pk), request)
