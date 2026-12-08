import json
from decimal import Decimal

from django.test import override_settings

from academics.models import SemesterResult
from rankings import services
from rankings.models import RankHistory

from .base import BaseAPITest, YEAR, make_student


def result(student, semester, sgpa, cgpa):
    return SemesterResult.objects.create(
        student=student, semester=semester, academic_year=YEAR, sgpa=Decimal(str(sgpa)), cgpa=Decimal(str(cgpa)),
        total_credits=Decimal("10"), earned_credits=Decimal("10"), credit_points=Decimal("80"), outcome="PASS")


class RankingTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        # CSE: A=9.0, B=8.0, C=8.0 (tie), D=7.0 ; ECE: E=9.5, F=6.0
        self.st = {}
        for n, (cg, ece) in {1: (9.0, False), 2: (8.0, False), 3: (8.0, False), 4: (7.0, False), 5: (9.5, True), 6: (6.0, True)}.items():
            s = make_student(self.w, n, batch=self.w.batch_ece if ece else self.w.batch)
            result(s, self.w.sem2, cg, cg)
            self.st[n] = s

    def ranks(self, scope, key=None):
        qs = RankHistory.objects.filter(scope=scope, is_current=True)
        if key is not None:
            qs = qs.filter(scope_key=str(key))
        return {r.student.enrollment_no: r.rank for r in qs.select_related("student")}

    def test_rank_group_tie_handling_and_percentile(self):
        rows = services.rank_group([(1, Decimal("9")), (2, Decimal("8")), (3, Decimal("8")), (4, Decimal("7"))])
        self.assertEqual([r["rank"] for r in rows], [1, 2, 2, 4])
        self.assertEqual([r["is_tied"] for r in rows], [False, True, True, False])
        self.assertEqual([float(r["percentile"]) for r in rows], [75.0, 25.0, 25.0, 0.0])

    def test_all_scopes_computed(self):
        run = services.recompute_rankings(self.w.admin)
        self.assertEqual(run.student_count, 6)
        college = self.ranks("COLLEGE")
        self.assertEqual(college, {"EN0005": 1, "EN0001": 2, "EN0002": 3, "EN0003": 3, "EN0004": 5, "EN0006": 6})
        self.assertEqual(self.ranks("BRANCH", self.w.cse.id), {"EN0001": 1, "EN0002": 2, "EN0003": 2, "EN0004": 4})
        self.assertEqual(self.ranks("BRANCH", self.w.ece.id), {"EN0005": 1, "EN0006": 2})
        self.assertEqual(set(self.ranks("YEAR", 1)), {f"EN000{i}" for i in range(1, 7)})  # semester 2 -> year 1
        self.assertEqual(self.ranks("SEMESTER", self.w.sem2.id)["EN0005"], 1)

    def test_rerun_keeps_history_and_single_current_row(self):
        services.recompute_rankings(self.w.admin)
        result_b = SemesterResult.objects.get(student=self.st[4], semester=self.w.sem2)
        result_b.cgpa = Decimal("9.9")
        result_b.save()
        services.recompute_rankings(self.w.admin, ["COLLEGE"])
        s = self.st[4]
        self.assertEqual(RankHistory.objects.filter(student=s, scope="COLLEGE").count(), 2)
        self.assertEqual(RankHistory.objects.filter(student=s, scope="COLLEGE", is_current=True).count(), 1)
        self.assertEqual(RankHistory.objects.get(student=s, scope="COLLEGE", is_current=True).rank, 1)
        self.assertEqual(RankHistory.objects.filter(student=s, scope="BRANCH", is_current=True).count(), 1)  # untouched scope

    def test_invalid_scope_rejected(self):
        r = self.admin_c.post("/api/v1/rankings/recompute/", {"scopes": ["GALAXY"]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_student_sees_only_own_rank_and_aggregates(self):
        services.recompute_rankings(self.w.admin)
        c = self.as_user(self.st[2].user)  # EN0002, tied 3rd in college
        r = c.get("/api/v1/rankings/me/")
        self.assertEqual(r.status_code, 200)
        college = next(x for x in r.data if x["scope"] == "COLLEGE")
        self.assertEqual((college["rank"], college["group_size"], college["is_tied"]), (3, 6, True))
        self.assertEqual(college["benchmark"]["group_average"], round((9 + 8 + 8 + 7 + 9.5 + 6) / 6, 2))
        raw = r.content.decode()
        for other in ("EN0001", "EN0003", "EN0004", "EN0005", "EN0006", "Stu1", "Stu3"):
            self.assertNotIn(other, raw)
        keys = set(college)
        self.assertEqual(keys, {"scope", "label", "rank", "group_size", "percentile", "score", "is_tied", "benchmark", "computed_at"})

    def test_dashboard_and_history_do_not_leak_others(self):
        services.recompute_rankings(self.w.admin)
        c = self.as_user(self.st[1].user)
        for url in ("/api/v1/dashboard/student/", "/api/v1/rankings/me/history/"):
            raw = c.get(url).content.decode()
            for other in ("EN0002", "EN0003", "EN0005"):
                self.assertNotIn(other, raw, url)

    @override_settings(RANKING_MIN_GROUP_SIZE=10)
    def test_benchmark_suppressed_for_small_cohorts(self):
        services.recompute_rankings(self.w.admin)
        r = self.as_user(self.st[1].user).get("/api/v1/rankings/me/")
        self.assertTrue(all(x["benchmark"] is None for x in r.data))
        self.assertTrue(all(isinstance(x["rank"], int) for x in r.data))

    def test_student_cannot_use_leaderboard_or_trigger(self):
        c = self.as_user(self.st[1].user)
        self.assertEqual(c.get("/api/v1/rankings/leaderboard/?scope=COLLEGE").status_code, 403)
        self.assertEqual(c.post("/api/v1/rankings/recompute/", {}, format="json").status_code, 403)
        self.assertEqual(c.get("/api/v1/rankings/runs/").status_code, 403)

    def test_admin_trigger_and_leaderboard(self):
        r = self.admin_c.post("/api/v1/rankings/recompute/", {}, format="json")
        self.assertEqual((r.status_code, r.data["students_ranked"]), (201, 6))
        lb = self.admin_c.get("/api/v1/rankings/leaderboard/?scope=COLLEGE").data
        self.assertEqual([x["rank"] for x in lb["results"]], [1, 2, 3, 3, 5, 6])
        self.assertEqual(self.admin_c.get("/api/v1/rankings/leaderboard/").status_code, 400)
        d = self.admin_c.get("/api/v1/dashboard/admin/").data
        self.assertEqual(d["ranking"]["last_run"]["students_ranked"], 6)
        self.assertEqual(d["totals"]["students"], 6)

    def test_inactive_students_excluded(self):
        self.st[1].status = "DROPPED"
        self.st[1].save()
        services.recompute_rankings(self.w.admin)
        self.assertNotIn("EN0001", self.ranks("COLLEGE"))
        self.assertEqual(self.ranks("COLLEGE")["EN0005"], 1)
