from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.urls import path
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Backlog, Branch, Department, SemesterResult
from academics.services import semester_subject_outcomes
from accounts.access import assigned_students_qs, faculty_assignments
from accounts.models import Faculty, Student
from accounts.permissions import IsAdmin, IsFaculty, IsStudent
from attendance import services as att
from attendance.models import AttendanceCorrection, AttendanceRecord, ClassSession
from audit.models import Notification
from audit.serializers import NotificationSerializer
from campusiq.utils import fnum
from rankings import services as rnk
from rankings.models import RankingRun


class StudentDashboardView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        s = request.user.student_profile
        results = list(SemesterResult.objects.filter(student=s).select_related("semester").order_by("semester__number"))
        latest = results[-1] if results else None
        semester = latest.semester if latest else s.course.semesters.filter(number=s.current_semester).first()
        overall = att.student_overall(s)
        notes = Notification.objects.filter(recipient=request.user)
        return Response({
            "profile": {
                "name": s.full_name,
                "enrollment_no": s.enrollment_no,
                "branch": s.branch.name,
                "branch_code": s.branch.code,
                "batch": s.batch.name,
                "course": s.course.name,
                "department": s.department.name,
                "admission_year": s.admission_year,
                "academic_year": s.academic_year,
                "current_semester": s.current_semester,
                "email": s.user.email,
            },
            "cgpa": fnum(latest.cgpa) if latest else None,
            "sgpa": fnum(latest.sgpa) if latest else None,
            "rankings": rnk.my_rankings(s),
            "attendance_percentage": overall["percentage"],
            "attendance_threshold": settings.ATTENDANCE_LOW_THRESHOLD,
            "backlog_count": Backlog.objects.filter(student=s, status=Backlog.Status.ACTIVE).count(),
            "semester_trend": [{"semester": r.semester.number, "sgpa": fnum(r.sgpa), "cgpa": fnum(r.cgpa)} for r in results],
            "subject_marks": semester_subject_outcomes(s, semester) if semester else [],
            "subject_marks_semester": semester.number if semester else None,
            "notifications": NotificationSerializer(notes[:10], many=True).data,
            "unread_notifications": notes.filter(is_read=False).count(),
        })


class FacultyDashboardView(APIView):
    permission_classes = [IsFaculty]

    def get(self, request):
        u = request.user
        assignments = list(faculty_assignments(u).select_related("subject", "batch"))
        pairs = {(a.subject_id, a.batch_id) for a in assignments}
        students = assigned_students_qs(u)

        low = []
        if pairs:
            rows = (AttendanceRecord.objects.filter(
                session__subject_id__in={p[0] for p in pairs}, session__batch_id__in={p[1] for p in pairs})
                .values("student_id", "student__enrollment_no", "student__user__first_name", "student__user__last_name",
                        "session__subject_id", "session__batch_id", "session__subject__code")
                .annotate(total=Count("id"), present=Count("id", filter=Q(status="PRESENT")),
                          absent=Count("id", filter=Q(status="ABSENT")), leave=Count("id", filter=Q(status="APPROVED_LEAVE"))))
            for r in rows:
                if (r["session__subject_id"], r["session__batch_id"]) not in pairs:
                    continue
                pct = att.percentage(r["present"], r["absent"], r["leave"])
                if pct is not None and pct < settings.ATTENDANCE_LOW_THRESHOLD:
                    low.append({"student_id": r["student_id"], "enrollment_no": r["student__enrollment_no"],
                                "name": f'{r["student__user__first_name"]} {r["student__user__last_name"]}'.strip(),
                                "subject": r["session__subject__code"], "percentage": pct})
            low.sort(key=lambda x: x["percentage"])

        latest = {}
        for sr in SemesterResult.objects.filter(student__in=students.values("pk")).order_by("semester__number"):
            latest[sr.student_id] = sr
        backlog_counts = dict(Backlog.objects.filter(student__in=students.values("pk"), status="ACTIVE")
                              .values_list("student_id").annotate(n=Count("id")))
        support = []
        for st in students:
            sr = latest.get(st.id)
            n = backlog_counts.get(st.id, 0)
            low_sgpa = sr is not None and float(sr.sgpa) < settings.ACADEMIC_SUPPORT_SGPA_THRESHOLD
            if low_sgpa or n:
                support.append({"student_id": st.id, "enrollment_no": st.enrollment_no, "name": st.full_name,
                                "latest_sgpa": fnum(sr.sgpa) if sr else None, "active_backlogs": n})
        support.sort(key=lambda x: (x["latest_sgpa"] is None, x["latest_sgpa"] or 0))

        return Response({
            "assigned_students": students.count(),
            "assignments": [{
                "id": a.id, "subject_id": a.subject_id, "subject_code": a.subject.code, "subject_name": a.subject.name,
                "batch_id": a.batch_id, "batch_name": a.batch.name, "academic_year": a.academic_year,
                "shortcuts": {"attendance": "/api/v1/attendance/sessions/", "marks": f"/api/v1/academics/assignments/{a.id}/students/"},
            } for a in assignments],
            "sessions_last_30_days": ClassSession.objects.filter(
                faculty__user=u, date__gte=timezone.localdate() - timedelta(days=30)).count(),
            "pending_corrections": AttendanceCorrection.objects.filter(
                status="PENDING", record__session__faculty__user=u).count(),
            "low_attendance_alerts": low[:50],
            "academic_support_alerts": support[:50],
            "thresholds": {"attendance": settings.ATTENDANCE_LOW_THRESHOLD, "sgpa": settings.ACADEMIC_SUPPORT_SGPA_THRESHOLD},
        })


class AdminDashboardView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        active = Student.objects.filter(status="ACTIVE")
        latest = rnk.latest_results_by_student()
        cg_by_branch = defaultdict(list)
        for sr in latest.values():
            cg_by_branch[sr.student.branch_id].append(float(sr.cgpa))
        att_by_branch = {r["branch_id"]: r["percentage"] for r in att.branch_overview()}
        branch_stats = [{
            "branch_id": b.id, "branch": b.name, "department": b.department.code, "students": b.n,
            "avg_cgpa": fnum(sum(cg_by_branch[b.id]) / len(cg_by_branch[b.id])) if cg_by_branch.get(b.id) else None,
            "attendance_percentage": att_by_branch.get(b.id),
        } for b in Branch.objects.select_related("department").annotate(n=Count("students", filter=Q(students__status="ACTIVE"))).order_by("code")]
        faculty_by_dept = dict(Faculty.objects.filter(user__is_active=True).values_list("department_id").annotate(n=Count("id")))
        dept_stats = [{"department_id": d.id, "department": d.name, "code": d.code, "students": d.n,
                       "faculty": faculty_by_dept.get(d.id, 0)}
                      for d in Department.objects.annotate(n=Count("students", filter=Q(students__status="ACTIVE"))).order_by("code")]
        total = AttendanceRecord.objects.aggregate(
            present=Count("id", filter=Q(status="PRESENT")), absent=Count("id", filter=Q(status="ABSENT")),
            leave=Count("id", filter=Q(status="APPROVED_LEAVE")), n=Count("id"))
        last = RankingRun.objects.first()
        return Response({
            "totals": {"students": active.count(), "faculty": Faculty.objects.filter(user__is_active=True).count(),
                       "departments": Department.objects.count(), "branches": Branch.objects.count()},
            "department_stats": dept_stats,
            "branch_stats": branch_stats,
            "attendance_overview": {
                "overall_percentage": att.percentage(total["present"], total["absent"], total["leave"]),
                "records": total["n"], "branches": att.branch_overview(),
                "sessions_last_30_days": ClassSession.objects.filter(
                    date__gte=timezone.localdate() - timedelta(days=30)).count(),
            },
            "ranking": {
                "last_run": {"id": last.id, "started_at": last.started_at, "students_ranked": last.student_count,
                             "scopes": last.scopes} if last else None,
                "recompute": {"method": "POST", "url": "/api/v1/rankings/recompute/"},
            },
        })


urlpatterns = [
    path("student/", StudentDashboardView.as_view(), name="dashboard-student"),
    path("faculty/", FacultyDashboardView.as_view(), name="dashboard-faculty"),
    path("admin/", AdminDashboardView.as_view(), name="dashboard-admin"),
]
