"""Feature extraction from Part 1 data. One bulk pass serves both training (per past semester) and live scoring."""
from collections import defaultdict

from django.db.models import Count, Q, Sum

from academics.models import Backlog, Result, SemesterResult
from attendance.models import AttendanceRecord
from attendance.services import percentage

FEATURES = ["attendance_pct", "internal_pct", "sgpa_drop", "active_backlogs"]
LABELS = {"attendance_pct": "Attendance", "internal_pct": "Internal marks", "sgpa_drop": "SGPA drop", "active_backlogs": "Active backlogs"}


class FeatureTable:
    def __init__(self, student_ids=None):
        ids = None if student_ids is None else list(student_ids)
        scope = (lambda qs, f="student_id": qs) if ids is None else (lambda qs, f="student_id": qs.filter(**{f"{f}__in": ids}))

        self.att, self.att_all = {}, defaultdict(lambda: [0, 0, 0])
        rows = scope(AttendanceRecord.objects.all()).values("student_id", "session__subject__semester__number").annotate(
            p=Count("id", filter=Q(status="PRESENT")), a=Count("id", filter=Q(status="ABSENT")), l=Count("id", filter=Q(status="APPROVED_LEAVE")))
        for r in rows:
            self.att[(r["student_id"], r["session__subject__semester__number"])] = (r["p"], r["a"], r["l"])
            acc = self.att_all[r["student_id"]]
            acc[0] += r["p"]; acc[1] += r["a"]; acc[2] += r["l"]

        self.internal = defaultdict(list)  # (student, semester) -> [pct per enrollment]
        res = scope(Result.objects.filter(assessment__assessment_type="INTERNAL"), "enrollment__student_id").values(
            "enrollment_id", "enrollment__student_id", "enrollment__subject__semester__number", "enrollment__subject__internal_max_marks"
        ).annotate(total=Sum("marks_obtained"))
        for r in res:
            mx = r["enrollment__subject__internal_max_marks"]
            if mx:
                self.internal[(r["enrollment__student_id"], r["enrollment__subject__semester__number"])].append(min(float(r["total"]), mx) / mx * 100)

        self.sgpa = defaultdict(list)
        for sid, num, sg in scope(SemesterResult.objects.all()).order_by("semester__number").values_list("student_id", "semester__number", "sgpa"):
            self.sgpa[sid].append((num, float(sg)))

        self.backlogs = defaultdict(list)
        for sid, num, st in scope(Backlog.objects.all()).values_list("student_id", "semester__number", "status"):
            self.backlogs[sid].append((num, st))

    def features(self, sid, sem, current=False):
        counts = self.att.get((sid, sem))
        if counts is None and current:
            counts = tuple(self.att_all[sid]) if sid in self.att_all else None
        attendance = percentage(*counts) if counts else None
        vals = self.internal.get((sid, sem))
        prior = [s for n, s in self.sgpa[sid] if n < sem]
        drop = round(prior[-2] - prior[-1], 3) if len(prior) >= 2 else 0.0
        if current:
            backlogs = sum(1 for _, st in self.backlogs[sid] if st == "ACTIVE")
        else:
            backlogs = sum(1 for n, _ in self.backlogs[sid] if n < sem)
        return {"attendance_pct": attendance, "internal_pct": round(sum(vals) / len(vals), 2) if vals else None,
                "sgpa_drop": drop, "active_backlogs": backlogs}


def current_features(student, table=None):
    table = table or FeatureTable([student.id])
    return table.features(student.id, student.current_semester, current=True)


def training_rows():
    """One row per published (student, semester): features known *before* the external exam -> label = semester FAIL."""
    table = FeatureTable(None)
    X, y = [], []
    for sid, sem, outcome in SemesterResult.objects.values_list("student_id", "semester__number", "outcome"):
        f = table.features(sid, sem)
        if f["attendance_pct"] is None and f["internal_pct"] is None:
            continue  # no early-warning signal for this row
        X.append(f)
        y.append(1 if outcome == "FAIL" else 0)
    return X, y
