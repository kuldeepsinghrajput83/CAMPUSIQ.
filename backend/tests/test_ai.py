import json
import urllib.error
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from academics import services as acad
from academics.models import Result
from ai_engine import advisor, ml, readiness, risk, services
from ai_engine.models import AdvisorPlan, RiskAssessment, TrainedModel
from attendance.models import AttendanceRecord, ClassSession
from audit.models import Notification
from placements.models import ApplicationStatus

from .base import BaseAPITest, YEAR, assessments, enroll, make_student, past
from .helpers2 import add_backlog, add_growth, drive, result, select

HEALTHY = {"attendance_pct": 92.0, "internal_pct": 78.0, "sgpa_drop": 0.0, "active_backlogs": 0}
BAD = {"attendance_pct": 40.0, "internal_pct": 30.0, "sgpa_drop": 2.0, "active_backlogs": 3}


def sessions(w, subject, statuses_by_student, days=6, batch=None):
    """statuses_by_student: {student: [status per session]} (len == days)."""
    batch = batch or w.batch
    for d in range(days):
        s = ClassSession.objects.create(subject=subject, batch=batch, faculty=w.faculty, date=past(days + 1 - d), start_time="09:00")
        AttendanceRecord.objects.bulk_create([AttendanceRecord(session=s, student=st, status=sts[d]) for st, sts in statuses_by_student.items()])


def training_world(w, n=60):
    """60 student-semesters: FAIL when attendance < 70% or internal < 45% (a learnable but noisy pattern)."""
    i_ass, _ = assessments(w, w.s1)
    for i in range(n):
        s = make_student(w, 100 + i, semester=2)
        e = enroll(s, w.s1)
        low_att, low_int = i % 3 == 0, i % 5 == 1
        present = 2 if low_att else (5 if i % 2 else 6)
        marks = 8 if low_int else (11 if low_att else 22 + (i % 6))
        Result.objects.create(enrollment=e, assessment=i_ass, marks_obtained=marks)
        sessions_for = {s: ["PRESENT"] * present + ["ABSENT"] * (6 - present)}
        sessions_for_dates = sessions_for
        for d in range(6):
            sess, _ = ClassSession.objects.get_or_create(subject=w.s1, batch=w.batch, date=past(7 - d), start_time="09:00", defaults={"faculty": w.faculty})
            AttendanceRecord.objects.create(session=sess, student=s, status=sessions_for[s][d])
        fail = (present / 6 * 100 < 70) or (marks / 30 * 100 < 45)
        result(s, w.sem1, 4.0 if fail else 8.0, outcome="FAIL" if fail else "PASS", backlog_count=1 if fail else 0)


class RuleTests(SimpleTestCase):
    def test_healthy_student_is_low(self):
        r = risk.assess_features(HEALTHY)
        self.assertEqual((r["level"], r["probability"], r["factors"]), ("LOW", 0.0, []))

    def test_each_rule_contributes_with_readable_message(self):
        pts = risk.rule_points({"attendance_pct": 55.0, "internal_pct": 40.0, "sgpa_drop": 1.2, "active_backlogs": 2})
        self.assertEqual({k: v[0] for k, v in pts.items()}, {"attendance_pct": 0.30, "internal_pct": 0.20, "sgpa_drop": 0.12, "active_backlogs": 0.20})
        self.assertIn("55%", pts["attendance_pct"][1])

    def test_boundaries(self):
        self.assertNotIn("attendance_pct", risk.rule_points({**HEALTHY, "attendance_pct": 75.0}))
        self.assertIn("attendance_pct", risk.rule_points({**HEALTHY, "attendance_pct": 74.9}))
        self.assertEqual(risk.rule_points({**HEALTHY, "active_backlogs": 1})["active_backlogs"][0], 0.10)

    def test_missing_data_adds_no_risk(self):
        r = risk.assess_features({"attendance_pct": None, "internal_pct": None, "sgpa_drop": 0.0, "active_backlogs": 0})
        self.assertEqual(r["level"], "LOW")

    def test_levels_follow_thresholds_and_hard_rules_override(self):
        mid = {**HEALTHY, "attendance_pct": 45.0, "active_backlogs": 3}  # 0.40 + 0.30 = 0.70
        self.assertEqual(risk.assess_features(mid)["level"], "HIGH")
        with override_settings(AI_RISK_THRESHOLDS={"high": 0.9, "medium": 0.5}):
            self.assertEqual(risk.assess_features(mid)["level"], "MEDIUM")
            self.assertEqual(risk.assess_features(BAD)["level"], "HIGH")  # rule probability 1.0 >= 0.75 override
        self.assertEqual(risk.assess_features({**HEALTHY, "attendance_pct": 70.0})["level"], "LOW")  # 0.15

    def test_top_factors_sorted_and_capped(self):
        r = risk.assess_features(BAD)
        self.assertEqual(len(r["factors"]), 3)
        self.assertEqual(r["factors"][0]["feature"], "attendance_pct")
        self.assertEqual([f["share"] for f in r["factors"]], sorted((f["share"] for f in r["factors"]), reverse=True))


class ModelTrainingTests(BaseAPITest):
    def test_insufficient_data_is_rejected_and_rules_still_work(self):
        r = self.admin_c.post("/api/v1/ai/models/train/", {"name": "RISK"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Not enough training data", str(r.data))
        self.assertIsNone(risk.assess_features(BAD, ml.get_active("RISK"))["ml_probability"])

    def test_train_real_model_and_hybrid_scoring(self):
        training_world(self.w)
        m = risk.train()
        self.assertEqual((m.name, m.version, m.algorithm, m.is_active), ("RISK", 1, "logistic", True))
        self.assertGreaterEqual(m.n_samples, 40)
        self.assertGreater(m.metrics["roc_auc"], 0.85)
        pair = ml.get_active("RISK")
        healthy, bad = risk.assess_features(HEALTHY, pair), risk.assess_features(BAD, pair)
        self.assertLess(healthy["ml_probability"], 0.3)
        self.assertGreater(bad["ml_probability"], 0.7)
        self.assertEqual((healthy["level"], bad["level"]), ("LOW", "HIGH"))
        self.assertIn("attendance_pct", {f["feature"] for f in bad["factors"]})
        self.assertTrue(all(f["ml_contribution"] is not None for f in bad["factors"]))
        # a student whose rules look mild but whom the model dislikes still gets a model-driven factor
        borderline = risk.assess_features({"attendance_pct": 66.0, "internal_pct": 40.0, "sgpa_drop": 0.0, "active_backlogs": 0}, pair)
        self.assertIsNotNone(borderline["ml_probability"])

    def test_retraining_versions_and_single_active(self):
        training_world(self.w)
        risk.train()
        m2 = risk.train("forest")
        self.assertEqual((m2.version, m2.algorithm), (2, "forest"))
        self.assertEqual(TrainedModel.objects.filter(name="RISK", is_active=True).count(), 1)
        out = risk.assess_features(BAD, ml.get_active("RISK"))
        self.assertGreater(out["ml_probability"], 0.5)
        self.assertIsNotNone(out["factors"][0]["ml_contribution"])

    def test_train_api_rbac(self):
        training_world(self.w)
        s = self.as_user(make_student(self.w, 1).user)
        self.assertEqual(s.post("/api/v1/ai/models/train/", {}, format="json").status_code, 403)
        self.assertEqual(self.faculty_c.post("/api/v1/ai/models/train/", {}, format="json").status_code, 403)
        self.assertEqual(self.faculty_c.get("/api/v1/ai/models/").status_code, 403)
        r = self.admin_c.post("/api/v1/ai/models/train/", {"name": "RISK", "algorithm": "forest"}, format="json")
        self.assertEqual((r.status_code, r.data["version"]), (201, 1))
        st = self.admin_c.get("/api/v1/ai/models/").data
        self.assertEqual(st["models"][0]["name"], "RISK")
        self.assertFalse(st["llm"]["configured"])
        self.assertEqual(self.admin_c.post("/api/v1/ai/models/train/", {"name": "X"}, format="json").status_code, 400)


class FeatureAndAlertTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.bad = make_student(self.w, 1)
        self.good = make_student(self.w, 2)
        self.ece = make_student(self.w, 3, batch=self.w.batch_ece)
        for s in (self.bad, self.good):
            enroll(s, self.w.s3)
        # semester-2 subject s3: bad attends 2/6, good 6/6
        sessions(self.w, self.w.s3, {self.bad: ["PRESENT"] * 2 + ["ABSENT"] * 4, self.good: ["PRESENT"] * 6})
        for sub in (self.w.s1, self.w.s2, self.w.s3):
            add_backlog(self.bad, sub)

    def test_live_features_come_from_part1_data(self):
        from ai_engine.features import current_features
        f = current_features(self.bad)
        self.assertEqual((f["attendance_pct"], f["active_backlogs"], f["sgpa_drop"]), (33.33, 3, 0.0))
        self.assertEqual(current_features(self.good)["attendance_pct"], 100.0)
        result(self.good, self.w.sem1, 8.0)
        self.assertEqual(current_features(self.good)["sgpa_drop"], 0.0)  # one semester => no drop

    def test_sgpa_drop_and_internal_marks_feature(self):
        from ai_engine.features import current_features
        s = make_student(self.w, 9, semester=3)
        result(s, self.w.sem1, 8.5)
        result(s, self.w.sem2, 7.0)
        self.assertEqual(current_features(s)["sgpa_drop"], 1.5)
        e = enroll(s, self.w.s3)
        i, _ = assessments(self.w, self.w.s3)
        Result.objects.create(enrollment=e, assessment=i, marks_obtained=18)
        s.current_semester = 2
        self.assertEqual(current_features(s)["internal_pct"], 60.0)

    def test_scan_scores_everyone_and_alerts_faculty_and_admin_once(self):
        out = services.scan_all(self.w.admin)
        self.assertEqual(out["students"], 3)
        self.assertEqual((out["counts"]["HIGH"], out["new_high_alerts"]), (1, 1))
        alerts = Notification.objects.filter(title__startswith="At-risk alert")
        self.assertEqual({n.recipient_id for n in alerts}, {self.w.faculty.user_id, self.w.admin.id})  # assigned faculty + admin only
        self.assertIn("EN0001", alerts[0].title)
        self.assertEqual(alerts[0].level, "ALERT")
        self.assertFalse(Notification.objects.filter(recipient=self.w.faculty2.user).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.bad.user, title__startswith="At-risk").exists())
        services.scan_all(self.w.admin)  # still HIGH -> no duplicate alert
        self.assertEqual(Notification.objects.filter(title__startswith="At-risk alert").count(), 2)

    def test_alert_fires_again_after_recovery_and_relapse(self):
        services.scan_all()
        n0 = Notification.objects.filter(title__startswith="At-risk alert").count()
        AttendanceRecord.objects.filter(student=self.bad).update(status="PRESENT")
        from academics.models import Backlog
        Backlog.objects.filter(student=self.bad).update(status="CLEARED")
        self.assertEqual(services.scan_all()["counts"]["HIGH"], 0)
        AttendanceRecord.objects.filter(student=self.bad).update(status="ABSENT")
        Backlog.objects.filter(student=self.bad).update(status="ACTIVE")
        services.scan_all()
        self.assertEqual(Notification.objects.filter(title__startswith="At-risk alert").count(), n0 * 2)

    def test_alerts_use_the_model_when_available(self):
        training_world(self.w)
        risk.train()
        services.assess_students([self.bad])
        last = RiskAssessment.objects.filter(student=self.bad).first()
        self.assertIsNotNone(last.ml_probability)
        self.assertIsNotNone(last.model_id)

    def test_scan_api_and_scoped_listing(self):
        self.assertEqual(self.faculty_c.post("/api/v1/ai/risk/scan/").status_code, 403)
        self.assertEqual(self.admin_c.post("/api/v1/ai/risk/scan/").status_code, 201)
        rows = self.faculty_c.get("/api/v1/ai/risk/students/").data["results"]
        self.assertEqual([r["enrollment_no"] for r in rows], ["EN0001", "EN0002"])  # ECE student not assigned; highest risk first
        self.assertEqual(rows[0]["level"], "HIGH")
        self.assertIn("probability", rows[0])
        self.assertEqual(len(self.faculty_c.get("/api/v1/ai/risk/students/?level=HIGH").data["results"]), 1)
        self.assertEqual(self.faculty_c.get("/api/v1/ai/risk/students/?level=NOPE").status_code, 400)
        self.assertEqual(self.admin_c.get("/api/v1/ai/risk/students/").data["count"], 3)
        sm = self.faculty_c.get("/api/v1/ai/risk/summary/").data
        self.assertEqual((sm["total"], sm["counts"]["HIGH"]), (2, 1))
        self.assertEqual(sm["top_factors"][0]["factor"], "Attendance")
        self.assertEqual(self.as_user(self.w.faculty2.user).get("/api/v1/ai/risk/students/").data["count"], 0)

    def test_listing_self_refreshes_without_scan(self):
        rows = self.faculty_c.get("/api/v1/ai/risk/students/").data["results"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(Notification.objects.filter(title__startswith="At-risk alert").exists())


class RiskRbacTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.a, self.b = make_student(self.w, 1), make_student(self.w, 2)
        self.e = make_student(self.w, 3, batch=self.w.batch_ece)
        self.ca = self.as_user(self.a.user)

    def test_student_only_sees_self_and_no_raw_probabilities(self):
        r = self.ca.get("/api/v1/ai/risk/me/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(r.data["level"], ("LOW", "MEDIUM", "HIGH"))
        self.assertNotIn("probability", r.data)
        for url in ("/api/v1/ai/risk/students/", "/api/v1/ai/risk/summary/", f"/api/v1/ai/risk/students/{self.b.id}/", "/api/v1/ai/risk/scan/",
                    f"/api/v1/ai/readiness/students/{self.b.id}/", "/api/v1/ai/readiness/summary/", "/api/v1/ai/models/"):
            self.assertEqual(self.ca.get(url).status_code if "scan" not in url else self.ca.post(url).status_code, 403, url)

    def test_staff_cannot_use_student_endpoints_and_scope_is_enforced(self):
        for url in ("/api/v1/ai/risk/me/", "/api/v1/ai/readiness/me/", "/api/v1/ai/advisor/me/"):
            self.assertEqual(self.faculty_c.get(url).status_code, 403, url)
        self.assertEqual(self.faculty_c.get(f"/api/v1/ai/risk/students/{self.a.id}/").status_code, 200)
        self.assertEqual(self.faculty_c.get(f"/api/v1/ai/risk/students/{self.e.id}/").status_code, 404)
        self.assertEqual(self.faculty_c.get(f"/api/v1/ai/readiness/students/{self.e.id}/").status_code, 404)
        self.assertEqual(self.admin_c.get(f"/api/v1/ai/risk/students/{self.e.id}/").status_code, 200)

    def test_unauthenticated(self):
        from rest_framework.test import APIClient
        for url in ("/api/v1/ai/risk/me/", "/api/v1/ai/readiness/me/", "/api/v1/ai/advisor/me/", "/api/v1/ai/models/"):
            self.assertEqual(APIClient().get(url).status_code, 401)


class ReadinessTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)

    def comp(self, r):
        return {c["key"]: c["score"] for c in r["components"]}

    def test_weighted_readiness_matches_hand_calculation(self):
        result(self.s, self.w.sem1, 8.0, 8.0)
        add_growth(self.s)  # skills 9/12, 3 projects, internships 1.5/2
        r = readiness.readiness(self.s)
        self.assertEqual(self.comp(r), {"cgpa": 100.0, "backlogs": 100.0, "skills": 75.0, "projects": 100.0, "internships": 75.0})
        self.assertEqual((r["readiness_pct"], r["label"]), (90.0, "Ready"))
        self.assertEqual({g["area"] for g in r["gaps"]}, {"skills", "internships"})

    def test_gaps_are_specific_and_prioritised(self):
        result(self.s, self.w.sem1, 6.0, 6.0)
        add_backlog(self.s, self.w.s1)
        add_backlog(self.s, self.w.s2)
        r = readiness.readiness(self.s)
        self.assertEqual(self.comp(r)["backlogs"], 30.0)
        by = {g["area"]: g["recommendation"] for g in r["gaps"]}
        self.assertIn("MA101", by["backlogs"])
        self.assertIn("6.00", by["cgpa"])
        self.assertIn("2.00", by["cgpa"])
        self.assertEqual([g["priority"] for g in r["gaps"]], [1, 2, 3, 4, 5])
        self.assertLess(r["readiness_pct"], 50)
        self.assertEqual(r["label"], "Building")

    def test_three_backlogs_zero_the_component_and_no_result_is_handled(self):
        for sub in (self.w.s1, self.w.s2, self.w.s3):
            add_backlog(self.s, sub)
        r = readiness.readiness(self.s)
        self.assertEqual((self.comp(r)["backlogs"], self.comp(r)["cgpa"]), (0.0, 0.0))
        self.assertIn("No published CGPA", {g["area"]: g["recommendation"] for g in r["gaps"]}["cgpa"])

    def test_drive_gaps_only_list_fixable_open_drives(self):
        result(self.s, self.w.sem1, 6.0, 6.0)
        fixable = drive(self.w, title="Fixable", min_cgpa=Decimal("7"))
        drive(self.w, title="Wrong branch", min_cgpa=Decimal("7"), branches=[self.w.ece])
        drive(self.w, title="Closed", min_cgpa=Decimal("7"), status="CLOSED")
        drive(self.w, title="Already eligible", min_cgpa=Decimal("5"))
        gaps = readiness.readiness(self.s)["drive_gaps"]
        self.assertEqual([g["title"] for g in gaps], ["Fixable"])
        self.assertIn("below", gaps[0]["needs"][0])
        select(self.s, fixable, ApplicationStatus.APPLIED)
        self.assertEqual(readiness.readiness(self.s)["drive_gaps"], [])

    def test_readiness_model_needs_real_outcomes(self):
        r = self.admin_c.post("/api/v1/ai/models/train/", {"name": "READINESS"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_readiness_model_trains_and_blends(self):
        d = drive(self.w, min_cgpa=Decimal("0"))
        for n in range(40):
            st = make_student(self.w, 200 + n)
            strong = n % 2 == 0
            result(st, self.w.sem1, 8.5 if strong else 5.5, 8.5 if strong else 5.5)
            if strong:
                add_growth(st, skills=(3, 3, 3, 3), projects=3, internships=("VERIFIED", "VERIFIED"), certs=())
            select(st, d, ApplicationStatus.SELECTED if strong else ApplicationStatus.REJECTED)
        m = readiness.train()
        self.assertEqual((m.name, m.is_active), ("READINESS", True))
        strong_student = make_student(self.w, 300)
        result(strong_student, self.w.sem1, 9, 9)
        add_growth(strong_student, skills=(4, 4, 4), projects=3, internships=("VERIFIED", "VERIFIED"), certs=())
        r = readiness.readiness(strong_student)
        self.assertIsNotNone(r["ml_pct"])
        self.assertGreater(r["ml_pct"], 60)

    def test_endpoints_and_summary_privacy(self):
        for n in range(2, 5):
            result(make_student(self.w, n), self.w.sem1, 8.0, 8.0)
        c = self.as_user(self.s.user)
        self.assertIn("readiness_pct", c.get("/api/v1/ai/readiness/me/").data)
        sm = self.faculty_c.get("/api/v1/ai/readiness/summary/").data
        self.assertEqual(sm["students"], 4)
        self.assertFalse(sm["by_branch"][0]["suppressed"])
        raw = str(sm)
        self.assertNotIn("EN000", raw)
        with override_settings(RANKING_MIN_GROUP_SIZE=10):
            sm = self.faculty_c.get("/api/v1/ai/readiness/summary/").data
            self.assertTrue(sm["by_branch"][0]["suppressed"])
            self.assertIsNone(sm["distribution"])


class FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


PLAN = {"summary": "Focus on attendance in MA101.", "priorities": [{"area": "Attendance", "action": "Attend all MA101 classes", "why": "33%", "timeframe": "4 weeks"}],
        "subject_focus": [{"subject": "MA101", "action": "Past papers"}], "weekly_plan": [{"week": 1, "focus": "Stabilise", "tasks": ["Attend", "Revise"]}], "career": ["Add a project"]}


class AdvisorTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)
        self.other = make_student(self.w, 2)
        self.c = self.as_user(self.s.user)
        for st in (self.s, self.other):
            enroll(st, self.w.s1)
            enroll(st, self.w.s2)
        i1, e1 = assessments(self.w, self.w.s1)
        i2, e2 = assessments(self.w, self.w.s2)
        fac = self.w.faculty.user
        for st, (a, b, c_, d) in ((self.s, (10, 25, 20, 45)), (self.other, (25, 60, 20, 45))):
            for ass, m in ((i1, a), (e1, b), (i2, c_), (e2, d)):
                acad.bulk_enter_results(fac, ass, [{"student": st.id, "marks_obtained": Decimal(m), "is_absent": False}])
        sessions(self.w, self.w.s1, {self.s: ["PRESENT"] * 2 + ["ABSENT"] * 4, self.other: ["PRESENT"] * 6})
        # MA101 was failed above (35%), so Part 1 already recorded an active backlog for self.s

    def test_fallback_plan_is_deterministic_and_data_driven(self):
        r = self.c.get("/api/v1/ai/advisor/me/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data["source"], r.data["fallback_reason"], r.data["llm_configured"]), ("FALLBACK", "no_api_key", False))
        text = json.dumps(r.data["plan"])
        self.assertIn("MA101", text)  # weak subject + low attendance subject come from the student's real records
        areas = [p["area"] for p in r.data["plan"]["priorities"]]
        self.assertIn("Attendance", areas)
        self.assertIn("Backlogs", areas)
        self.assertEqual(len(r.data["plan"]["weekly_plan"]), 4)
        att = next(p for p in r.data["plan"]["priorities"] if p["area"] == "Attendance")
        self.assertIn("about 10 consecutive", att["action"])  # 2 present, 4 absent: ceil((0.75*6 - 2) / 0.25) = 10
        self.assertEqual(att["action"].count("MA101"), 1)

    def test_classes_needed_math(self):
        self.assertEqual(advisor.classes_needed(2, 4, 0, 75), 10)
        self.assertEqual(advisor.classes_needed(9, 1, 0, 75), 0)
        self.assertEqual(advisor.classes_needed(0, 0, 0, 75), 0)

    def test_healthy_student_gets_momentum_plan(self):
        self.assertEqual(self.as_user(self.other.user).get("/api/v1/ai/advisor/me/").data["plan"]["priorities"][0]["area"], "Momentum")

    def test_cache_cooldown_and_refresh(self):
        first = self.c.get("/api/v1/ai/advisor/me/").data
        again = self.c.get("/api/v1/ai/advisor/me/")
        self.assertFalse(again.data["generated_now"])
        self.assertEqual(AdvisorPlan.objects.filter(student=self.s).count(), 1)
        post = self.c.post("/api/v1/ai/advisor/me/")
        self.assertEqual((post.status_code, post.data["generated_now"]), (200, False))  # inside cooldown -> cached
        with override_settings(AI_ADVISOR_COOLDOWN_MINUTES=0):
            post = self.c.post("/api/v1/ai/advisor/me/")
            self.assertEqual((post.status_code, post.data["generated_now"]), (201, True))
        self.assertEqual(AdvisorPlan.objects.filter(student=self.s).count(), 2)
        self.assertNotEqual(first["created_at"], post.data["created_at"])

    @override_settings(AI_LLM_API_KEY="test-key", AI_LLM_PROVIDER="anthropic")
    def test_llm_path_anthropic_sends_deidentified_context(self):
        with patch("ai_engine.advisor.urllib.request.urlopen", return_value=FakeResp({"content": [{"type": "text", "text": json.dumps(PLAN)}]})) as m:
            r = self.c.post("/api/v1/ai/advisor/me/")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data["source"], r.data["plan"]["summary"], r.data["fallback_reason"]), ("LLM", PLAN["summary"], ""))
        self.assertTrue(r.data["llm_configured"])
        req = m.call_args[0][0]
        self.assertTrue(req.full_url.endswith("/v1/messages"))
        self.assertEqual(req.get_header("X-api-key"), "test-key")
        body = req.data.decode()
        for pii in ("EN0001", "Stu1", "s1@example.com", self.s.user.username):
            self.assertNotIn(pii, body)
        self.assertIn("MA101", body)  # real academic facts are included
        self.assertEqual(json.loads(body)["messages"][0]["role"], "user")

    @override_settings(AI_LLM_API_KEY="k", AI_LLM_PROVIDER="openai", AI_LLM_BASE_URL="http://llm.local/v1", AI_LLM_MODEL="m1")
    def test_llm_path_openai_compatible_with_fenced_json(self):
        content = "Here you go:\n```json\n" + json.dumps(PLAN) + "\n```"
        with patch("ai_engine.advisor.urllib.request.urlopen", return_value=FakeResp({"choices": [{"message": {"content": content}}]})) as m:
            r = self.c.post("/api/v1/ai/advisor/me/")
        self.assertEqual(r.data["source"], "LLM")
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "http://llm.local/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer k")
        self.assertEqual(json.loads(req.data)["model"], "m1")

    @override_settings(AI_LLM_API_KEY="k")
    def test_any_llm_failure_degrades_to_fallback(self):
        cases = {
            "llm_error:no_json": FakeResp({"content": [{"type": "text", "text": "sorry, no"}]}),
            "llm_error:schema_mismatch": FakeResp({"content": [{"type": "text", "text": json.dumps({"summary": "x", "priorities": []})}]}),
            "llm_error:http_500": urllib.error.HTTPError("u", 500, "boom", {}, None),
            "llm_error:network_error": urllib.error.URLError("down"),
            "llm_error:bad_response": FakeResp.__new__(FakeResp),
        }
        for reason, effect in cases.items():
            AdvisorPlan.objects.all().delete()
            kw = {"side_effect": effect} if isinstance(effect, Exception) else {"return_value": effect}
            if reason.endswith("bad_response"):
                effect._b = b"<html>not json</html>"
            with override_settings(AI_ADVISOR_COOLDOWN_MINUTES=0), patch("ai_engine.advisor.urllib.request.urlopen", **kw):
                r = self.c.post("/api/v1/ai/advisor/me/")
            self.assertEqual((r.data["source"], r.data["fallback_reason"]), ("FALLBACK", reason))
            self.assertTrue(r.data["plan"]["priorities"])

    def test_llm_output_is_sanitised(self):
        plan = {**PLAN, "summary": "x" * 5000, "priorities": [{"area": "A", "action": "do\n\n   it", "why": "y" * 2000, "timeframe": "now"}], "weekly_plan": "garbage"}
        out = advisor.parse_plan("```" + json.dumps(plan) + "```")
        self.assertEqual(len(out["summary"]), 800)
        self.assertEqual(out["priorities"][0]["action"], "do it")
        self.assertEqual(len(out["priorities"][0]["why"]), 300)
        self.assertEqual(out["weekly_plan"], [])

    def test_students_only_see_their_own_plan(self):
        self.c.get("/api/v1/ai/advisor/me/")
        other = self.as_user(self.other.user).get("/api/v1/ai/advisor/me/").data
        self.assertNotIn("Attendance", [p["area"] for p in other["plan"]["priorities"]])
        self.assertEqual(AdvisorPlan.objects.count(), 2)
