from decimal import Decimal

from academics import services
from academics.models import Backlog, GradingRule, SemesterResult

from .base import BANDS, BaseAPITest, YEAR, assessments, enroll, make_student


class GradingTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.stu = make_student(self.w, 1)
        self.fac = self.w.faculty.user
        self.a = {s.code: assessments(self.w, s) for s in (self.w.s1, self.w.s2, self.w.s3)}
        for s in (self.w.s1, self.w.s2, self.w.s3):
            enroll(self.stu, s)

    def enter(self, code, internal, external, ext_absent=False):
        i, e = self.a[code]
        services.bulk_enter_results(self.fac, i, [{"student": self.stu.id, "marks_obtained": Decimal(str(internal)), "is_absent": False}])
        if external is not None:
            services.bulk_enter_results(self.fac, e, [{"student": self.stu.id, "marks_obtained": Decimal(str(external)), "is_absent": ext_absent}])

    def test_sgpa_uses_credit_weighted_grade_points(self):
        self.enter("MA101", 25, 60)   # 85%  -> A+ 9, 4 cr
        self.enter("PH101", 20, 45)   # 65%  -> B+ 7, 3 cr
        sr = SemesterResult.objects.get(student=self.stu, semester=self.w.sem1)
        self.assertEqual(sr.sgpa.quantize(Decimal("0.01")), Decimal("8.14"))  # (36+21)/7
        self.assertEqual(sr.cgpa.quantize(Decimal("0.01")), Decimal("8.14"))
        self.assertEqual(sr.outcome, "PASS")
        self.assertEqual(Backlog.objects.filter(student=self.stu).count(), 0)

    def test_cgpa_accumulates_across_semesters(self):
        self.enter("MA101", 25, 60)
        self.enter("PH101", 20, 45)
        self.enter("CS201", 29, 67)   # 96% -> O 10, 4 cr
        s2 = SemesterResult.objects.get(student=self.stu, semester=self.w.sem2)
        self.assertEqual(s2.sgpa.quantize(Decimal("0.01")), Decimal("10.00"))
        self.assertEqual(s2.cgpa.quantize(Decimal("0.01")), Decimal("8.82"))  # (57+40)/11
        self.assertEqual(services.student_cgpa(self.stu).quantize(Decimal("0.01")), Decimal("8.82"))

    def test_grading_is_configurable_not_hardcoded(self):
        self.enter("MA101", 25, 60)
        self.enter("PH101", 20, 45)
        new = [dict(b) for b in BANDS]
        new[1]["points"] = 8  # A+ now worth 8
        GradingRule.objects.filter(pk=self.w.rule.pk).update(bands=new)
        res = services.compute_semester_result(self.stu, self.w.sem1)
        self.assertEqual(Decimal(str(res["sgpa"])).quantize(Decimal("0.01")), Decimal("7.57"))  # (32+21)/7

    def test_cgpa_method_average_of_sgpa(self):
        self.enter("MA101", 25, 60)
        self.enter("PH101", 20, 45)
        GradingRule.objects.filter(pk=self.w.rule.pk).update(cgpa_method="AVERAGE_OF_SGPA")
        self.enter("CS201", 29, 67)
        s2 = SemesterResult.objects.get(student=self.stu, semester=self.w.sem2)
        self.assertEqual(s2.cgpa.quantize(Decimal("0.01")), Decimal("9.07"))  # (8.1429+10)/2

    def test_incomplete_semester_is_not_published(self):
        self.enter("MA101", 25, 60)  # PH101 has no marks yet
        self.assertFalse(SemesterResult.objects.filter(student=self.stu).exists())
        res = services.compute_semester_result(self.stu, self.w.sem1)
        self.assertFalse(res["complete"])
        self.assertEqual(res["missing_subjects"], ["PH101"])

    def test_backlog_created_on_fail_and_cleared_on_reattempt(self):
        self.enter("MA101", 10, 20)   # 30% < 40% -> F
        self.enter("PH101", 20, 45)
        bl = Backlog.objects.get(student=self.stu, subject=self.w.s1)
        self.assertEqual(bl.status, "ACTIVE")
        sr = SemesterResult.objects.get(student=self.stu, semester=self.w.sem1)
        self.assertEqual((sr.outcome, sr.backlog_count), ("FAIL", 1))
        self.assertEqual(sr.sgpa.quantize(Decimal("0.01")), Decimal("3.00"))  # (0*4 + 7*3)/7
        self.assertEqual(services.active_backlog_count(self.stu), 1)
        # re-attempt (attempt 2) and pass
        e2 = enroll(self.stu, self.w.s1, attempt=2, year="2026-27")
        from academics.models import Assessment
        ri = Assessment.objects.create(subject=self.w.s1, batch=self.w.batch, name="Mid", assessment_type="INTERNAL", max_marks=30, academic_year="2026-27")
        re_ = Assessment.objects.create(subject=self.w.s1, batch=self.w.batch, name="End", assessment_type="EXTERNAL", max_marks=70, academic_year="2026-27")
        services.bulk_enter_results(self.fac, ri, [{"student": self.stu.id, "marks_obtained": Decimal("25"), "is_absent": False}])
        services.bulk_enter_results(self.fac, re_, [{"student": self.stu.id, "marks_obtained": Decimal("60"), "is_absent": False}])
        bl.refresh_from_db()
        self.assertEqual(bl.status, "CLEARED")
        self.assertEqual(services.active_backlog_count(self.stu), 0)
        self.assertEqual(e2.attempt, 2)

    def test_absent_in_external_fails_subject(self):
        self.enter("MA101", 28, 0, ext_absent=True)
        out = services.semester_subject_outcomes(self.stu, self.w.sem1)
        ma = next(o for o in out if o["subject_code"] == "MA101")
        self.assertFalse(ma["passed"])

    def test_component_pass_marks_enforced(self):
        self.w.s1.external_pass_marks = 28
        self.w.s1.save()
        self.enter("MA101", 30, 25)   # 55% total but external below 28
        ma = next(o for o in services.semester_subject_outcomes(self.stu, self.w.sem1) if o["subject_code"] == "MA101")
        self.assertFalse(ma["passed"])

    def test_internal_marks_capped_at_subject_max(self):
        from academics.models import Assessment
        extra = Assessment.objects.create(subject=self.w.s1, batch=self.w.batch, name="Quiz", assessment_type="INTERNAL", max_marks=30, academic_year=YEAR)
        services.bulk_enter_results(self.fac, extra, [{"student": self.stu.id, "marks_obtained": Decimal("20"), "is_absent": False}])
        self.enter("MA101", 25, 50)
        ma = next(o for o in services.semester_subject_outcomes(self.stu, self.w.sem1) if o["subject_code"] == "MA101")
        self.assertEqual(ma["internal_marks"], 30.0)

    def test_marks_validation(self):
        i, _ = self.a["MA101"]
        c = self.faculty_c
        over = {"assessment": i.id, "entries": [{"student": self.stu.id, "marks_obtained": "31"}]}
        self.assertEqual(c.post("/api/v1/academics/results/bulk/", over, format="json").status_code, 400)
        neg = {"assessment": i.id, "entries": [{"student": self.stu.id, "marks_obtained": "-1"}]}
        self.assertEqual(c.post("/api/v1/academics/results/bulk/", neg, format="json").status_code, 400)
        ghost = {"assessment": i.id, "entries": [{"student": 99999, "marks_obtained": "5"}]}
        self.assertEqual(c.post("/api/v1/academics/results/bulk/", ghost, format="json").status_code, 400)
        dup = {"assessment": i.id, "entries": [{"student": self.stu.id, "marks_obtained": "5"}] * 2}
        self.assertEqual(c.post("/api/v1/academics/results/bulk/", dup, format="json").status_code, 400)

    def test_no_active_rule_is_a_clear_error(self):
        GradingRule.objects.all().update(is_active=False)
        r = self.admin_c.post("/api/v1/academics/semester-results/compute/", {"semester": self.w.sem1.id, "student": self.stu.id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_student_transcript_endpoint_and_dashboard(self):
        self.enter("MA101", 25, 60)
        self.enter("PH101", 20, 45)
        c = self.as_user(self.stu.user)
        t = c.get("/api/v1/academics/me/results/").data
        self.assertEqual(t["semesters"][0]["sgpa"], 8.14)
        d = c.get("/api/v1/dashboard/student/").data
        self.assertEqual((d["cgpa"], d["sgpa"], d["backlog_count"]), (8.14, 8.14, 0))
        self.assertEqual(len(d["subject_marks"]), 2)
        self.assertTrue(any("result" in n["title"].lower() for n in d["notifications"]))

    def test_admin_compute_endpoint_and_bulk_enroll(self):
        other = make_student(self.w, 9)
        r = self.admin_c.post("/api/v1/academics/enrollments/bulk/", {"batch": self.w.batch.id, "subject": self.w.s1.id, "academic_year": YEAR}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["created"], 1)  # self.stu already enrolled
        r = self.admin_c.post("/api/v1/academics/semester-results/compute/", {"semester": self.w.sem1.id, "batch": self.w.batch.id}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["computed"], 0)
        self.assertTrue(r.data["incomplete"])
        self.assertTrue(other.enrollments.exists())
