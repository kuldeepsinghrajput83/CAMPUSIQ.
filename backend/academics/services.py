"""Academic engine. All grading maths is driven by the active GradingRule row (no hardcoded formula)."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.access import faculty_assigned_to
from accounts.models import Student
from audit.services import log_action, notify

from .models import (
    Assessment, AssessmentType, Backlog, EnrollmentStatus, GradingRule, Result, Semester, SemesterResult,
    StudentEnrollment,
)

ZERO = Decimal("0")


def q(value, places=2):
    return Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def get_active_grading_rule(course=None):
    rule = None
    if course is not None:
        rule = GradingRule.objects.filter(is_active=True, course=course).first()
    rule = rule or GradingRule.objects.filter(is_active=True, course__isnull=True).first()
    if not rule:
        raise ValidationError({"detail": "No active grading rule is configured. Create one under grading-rules."})
    return rule


def grade_for(rule, percent):
    for b in sorted(rule.bands, key=lambda b: Decimal(str(b["min_percent"])), reverse=True):
        if percent >= Decimal(str(b["min_percent"])):
            return b["grade"], Decimal(str(b["points"]))
    return rule.fail_grade, rule.fail_grade_points


def subject_outcome(enrollment, rule):
    """Marks -> grade for one enrollment. Uses prefetched results when available."""
    subj = enrollment.subject
    rows = list(enrollment.results.all())
    internal = [r for r in rows if r.assessment.assessment_type == AssessmentType.INTERNAL]
    external = [r for r in rows if r.assessment.assessment_type == AssessmentType.EXTERNAL]
    i_marks = min(sum((r.marks_obtained for r in internal), ZERO), Decimal(subj.internal_max_marks))
    e_marks = min(sum((r.marks_obtained for r in external), ZERO), Decimal(subj.external_max_marks))
    complete = (subj.external_max_marks == 0 or bool(external)) and (subj.internal_max_marks == 0 or bool(internal))
    total_max = Decimal(subj.internal_max_marks + subj.external_max_marks)
    total = i_marks + e_marks
    percent = (total * 100 / total_max) if total_max else ZERO
    ext_absent = any(r.is_absent for r in external)
    passed = (
        complete and not ext_absent and i_marks >= subj.internal_pass_marks and e_marks >= subj.external_pass_marks
        and percent >= rule.pass_percentage
    )
    grade, points = grade_for(rule, percent) if passed else (rule.fail_grade, rule.fail_grade_points)
    return {
        "enrollment_id": enrollment.id, "attempt": enrollment.attempt, "academic_year": enrollment.academic_year,
        "subject_id": subj.id, "subject_code": subj.code, "subject_name": subj.name, "credits": float(subj.credits),
        "internal_marks": float(i_marks), "internal_max": subj.internal_max_marks,
        "external_marks": float(e_marks), "external_max": subj.external_max_marks,
        "total": float(total), "total_max": int(total_max), "percent": float(q(percent)),
        "grade": grade if complete else None, "grade_points": float(points) if complete else None,
        "passed": passed if complete else None, "complete": complete,
        "_credits": subj.credits, "_points": points,
    }


def latest_enrollments(student, semester):
    qs = (StudentEnrollment.objects.filter(student=student, subject__semester=semester)
          .select_related("subject").prefetch_related("results__assessment").order_by("subject_id", "-attempt"))
    out = {}
    for e in qs:
        out.setdefault(e.subject_id, e)
    return out


def semester_subject_outcomes(student, semester, rule=None):
    rule = rule or get_active_grading_rule(student.course)
    outs = [subject_outcome(e, rule) for e in latest_enrollments(student, semester).values()]
    return [{k: v for k, v in o.items() if not k.startswith("_")} for o in sorted(outs, key=lambda o: o["subject_code"])]


def recompute_cgpa(student):
    rule = get_active_grading_rule(student.course)
    results = list(SemesterResult.objects.filter(student=student).order_by("semester__number"))
    cum_points = cum_credits = ZERO
    sgpas = []
    for r in results:
        cum_points += r.credit_points
        cum_credits += r.total_credits
        sgpas.append(r.sgpa)
        if rule.cgpa_method == GradingRule.CgpaMethod.CREDIT_WEIGHTED:
            cg = cum_points / cum_credits if cum_credits else ZERO
        else:
            cg = sum(sgpas, ZERO) / len(sgpas)
        r.cgpa = q(cg, rule.decimal_places)
    SemesterResult.objects.bulk_update(results, ["cgpa"])


def _sync_backlogs(student, semester, enrollments, outcomes):
    today = timezone.localdate()
    new_backlogs = []
    for o in outcomes:
        enr = enrollments[o["subject_id"]]
        if not o["passed"]:
            bl, created = Backlog.objects.get_or_create(
                student=student, subject_id=o["subject_id"],
                defaults={"semester": semester, "failed_academic_year": enr.academic_year},
            )
            if created or bl.status == Backlog.Status.CLEARED:
                if not created:
                    bl.status, bl.cleared_on, bl.cleared_academic_year = Backlog.Status.ACTIVE, None, ""
                    bl.save()
                new_backlogs.append(o["subject_code"])
        else:
            Backlog.objects.filter(student=student, subject_id=o["subject_id"], status=Backlog.Status.ACTIVE).update(
                status=Backlog.Status.CLEARED, cleared_on=today, cleared_academic_year=enr.academic_year
            )
    return new_backlogs


@transaction.atomic
def compute_semester_result(student, semester, rule=None):
    """Returns {'complete': bool, ...}. Persists SemesterResult + backlogs only when every subject has marks."""
    rule = rule or get_active_grading_rule(student.course)
    enrollments = latest_enrollments(student, semester)
    if not enrollments:
        return {"complete": False, "reason": "No enrollments for this semester."}
    outcomes = [subject_outcome(e, rule) for e in enrollments.values()]
    missing = [o["subject_code"] for o in outcomes if not o["complete"]]
    if missing:
        return {"complete": False, "missing_subjects": missing}
    total_credits = sum((o["_credits"] for o in outcomes), ZERO)
    credit_points = sum((o["_points"] * o["_credits"] for o in outcomes), ZERO)
    earned = sum((o["_credits"] for o in outcomes if o["passed"]), ZERO)
    sgpa = credit_points / total_credits if total_credits else ZERO
    failed = sum(1 for o in outcomes if not o["passed"])
    year = max(e.academic_year for e in enrollments.values())
    sr, created = SemesterResult.objects.update_or_create(
        student=student, semester=semester,
        defaults=dict(
            academic_year=year, sgpa=q(sgpa, rule.decimal_places), cgpa=q(sgpa, rule.decimal_places),
            total_credits=total_credits, earned_credits=earned, credit_points=q(credit_points, 2),
            backlog_count=failed, outcome=SemesterResult.Outcome.FAIL if failed else SemesterResult.Outcome.PASS,
            grading_rule=rule,
        ),
    )
    new_backlogs = _sync_backlogs(student, semester, enrollments, outcomes)
    recompute_cgpa(student)
    sr.refresh_from_db()
    notify(student.user, f"Semester {semester.number} result published",
           f"SGPA {sr.sgpa:.2f}, CGPA {sr.cgpa:.2f}.", "SUCCESS")
    if new_backlogs:
        notify(student.user, "Backlog recorded", f"Not cleared: {', '.join(new_backlogs)}.", "ALERT")
    return {"complete": True, "sgpa": float(sr.sgpa), "cgpa": float(sr.cgpa), "backlogs": failed}


def recompute_for(student_ids, semester_ids):
    done = 0
    for student in Student.objects.filter(id__in=student_ids).select_related("course", "user"):
        for sem in Semester.objects.filter(id__in=semester_ids):
            if compute_semester_result(student, sem).get("complete"):
                done += 1
    return done


def student_cgpa(student):
    last = SemesterResult.objects.filter(student=student).order_by("-semester__number").first()
    return last.cgpa if last else None


def active_backlog_count(student):
    return Backlog.objects.filter(student=student, status=Backlog.Status.ACTIVE).count()


def roster(subject_id, batch_id, academic_year):
    return (StudentEnrollment.objects
            .filter(subject_id=subject_id, student__batch_id=batch_id, academic_year=academic_year,
                    status=EnrollmentStatus.ENROLLED, student__status="ACTIVE")
            .select_related("student__user").order_by("student__enrollment_no"))


@transaction.atomic
def enroll_batch(batch, subject, academic_year, actor=None):
    if subject.semester.course_id != batch.course_id:
        raise ValidationError({"subject": "Subject does not belong to the batch's course."})
    if subject.branch_id and subject.branch_id != batch.branch_id:
        raise ValidationError({"subject": "Subject is for a different branch."})
    students = Student.objects.filter(batch=batch, status="ACTIVE")
    existing = set(StudentEnrollment.objects.filter(subject=subject, attempt=1).values_list("student_id", flat=True))
    new = [StudentEnrollment(student=s, subject=subject, academic_year=academic_year) for s in students if s.id not in existing]
    StudentEnrollment.objects.bulk_create(new)
    log_action(actor, "ENROLL_BATCH", "Subject", subject.id, {"batch": batch.id, "created": len(new)})
    return len(new)


@transaction.atomic
def bulk_enter_results(actor, assessment, entries):
    """entries: [{'student': id, 'marks_obtained': Decimal, 'is_absent': bool}] — all-or-nothing."""
    if actor.role == "FACULTY" and not faculty_assigned_to(actor, assessment.subject_id, assessment.batch_id):
        raise PermissionDenied("You are not assigned to this subject/batch.")
    ids = [e["student"] for e in entries]
    if len(ids) != len(set(ids)):
        raise ValidationError({"entries": "Duplicate students in request."})
    enrollments = {
        e.student_id: e for e in StudentEnrollment.objects.filter(
            subject=assessment.subject, student_id__in=ids, academic_year=assessment.academic_year,
            student__batch=assessment.batch, status=EnrollmentStatus.ENROLLED,
        )
    }
    errors = []
    for e in entries:
        if e["student"] not in enrollments:
            errors.append({"student": e["student"], "error": "Not enrolled in this subject/batch/year."})
        elif not e["is_absent"] and e["marks_obtained"] > assessment.max_marks:
            errors.append({"student": e["student"], "error": f"Marks exceed maximum ({assessment.max_marks})."})
    if errors:
        raise ValidationError({"entries": errors})
    for e in entries:
        Result.objects.update_or_create(
            enrollment=enrollments[e["student"]], assessment=assessment,
            defaults={"marks_obtained": ZERO if e["is_absent"] else e["marks_obtained"], "is_absent": e["is_absent"],
                      "entered_by": actor},
        )
    recomputed = recompute_for(ids, [assessment.subject.semester_id])
    log_action(actor, "MARKS_ENTRY", "Assessment", assessment.id, {"count": len(entries)})
    return {"saved": len(entries), "semester_results_recomputed": recomputed}


def transcript(student):
    rule = get_active_grading_rule(student.course)
    sems = SemesterResult.objects.filter(student=student).select_related("semester").order_by("semester__number")
    out = []
    for sr in sems:
        out.append({
            "semester": sr.semester.number, "semester_id": sr.semester_id, "academic_year": sr.academic_year,
            "sgpa": float(sr.sgpa), "cgpa": float(sr.cgpa), "total_credits": float(sr.total_credits),
            "earned_credits": float(sr.earned_credits), "outcome": sr.outcome,
            "subjects": semester_subject_outcomes(student, sr.semester, rule),
        })
    backlogs = [
        {"subject_code": b.subject.code, "subject_name": b.subject.name, "semester": b.semester.number,
         "status": b.status, "failed_academic_year": b.failed_academic_year, "cleared_on": b.cleared_on}
        for b in Backlog.objects.filter(student=student).select_related("subject", "semester").order_by("semester__number")
    ]
    cg = student_cgpa(student)
    return {"enrollment_no": student.enrollment_no, "name": student.full_name, "cgpa": float(cg) if cg is not None else None,
            "active_backlogs": sum(1 for b in backlogs if b["status"] == "ACTIVE"), "semesters": out, "backlogs": backlogs}
