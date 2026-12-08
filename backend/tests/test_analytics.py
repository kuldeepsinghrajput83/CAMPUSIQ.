from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from attendance.models import AttendanceRecord, ClassSession

from .base import BaseAPITest, YEAR, make_student, past
from .helpers2 import drive, result, second_department, select


class AnalyticsTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        # CSE: cgpas 9, 8, 7, 5 ; placed: 9 -> 12 LPA, 8 -> 6 LPA (also selected for 10 LPA drive => best = 10)
        self.st = {}
        for n, cg in {1: 9.0, 2: 8.0, 3: 7.0, 4: 5.0}.items():
            s = make_student(self.w, n)
            result(s, self.w.sem1, cg, cg)
            self.st[n] = s
        self.big = drive(self.w, title="Big", package_lpa=12, min_cgpa=0)
        self.mid = drive(self.w, title="Mid", package_lpa=6, min_cgpa=0)
        self.top = drive(self.w, title="Top", package_lpa=10, min_cgpa=0)
        select(self.st[1], self.big)
        select(self.st[2], self.mid)
        select(self.st[2], self.top)
        select(self.st[3], self.mid, "REJECTED")

    def get(self, name, client=None, qs=""):
        r = (client or self.admin_c).get(f"/api/v1/analytics/{name}/{qs}")
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    @override_settings(RANKING_MIN_GROUP_SIZE=2)
    def test_department_stats_and_best_package_per_student(self):
        row = self.get("departments")[0]
        self.assertEqual((row["students"], row["applicants"], row["placed"], row["placement_rate"]), (4, 3, 2, 50.0))
        self.assertEqual((row["avg_package"], row["highest_package"]), (11.0, 12.0))  # student 2 counted once at 10, not 6+10

    def test_branch_stats(self):
        make_student(self.w, 20, batch=self.w.batch_ece)
        rows = {r["label"]: r for r in self.get("branches")}
        self.assertEqual(rows["Computer Science"]["placed"], 2)
        self.assertTrue(rows["Electronics"]["suppressed"])  # 1 student < k

    @override_settings(RANKING_MIN_GROUP_SIZE=2)
    def test_package_distribution(self):
        d = self.get("package-distribution")
        self.assertFalse(d["suppressed"])
        by = {b["label"]: b["count"] for b in d["buckets"]}
        self.assertEqual((by["10–15"], by["< 4 LPA"], sum(by.values())), (2, 0, 2))

    @override_settings(RANKING_MIN_GROUP_SIZE=5)
    def test_small_cohorts_are_suppressed(self):
        self.assertTrue(self.get("departments")[0]["suppressed"])
        self.assertTrue(self.get("package-distribution")["suppressed"])
        self.assertIsNone(self.get("cgpa-vs-placement")["correlation"])
        self.assertIsNone(self.get("overview")["placement_rate"])

    def test_cgpa_vs_placement_bands_and_correlation(self):
        d = self.get("cgpa-vs-placement")
        self.assertEqual(d["n"], 4)
        self.assertGreater(d["correlation"], 0.5)  # higher CGPA <-> placed
        by = {b["band"]: b for b in d["bands"]}
        self.assertTrue(by["8–9"]["suppressed"])  # single student bands hidden
        make_extra = [make_student(self.w, 30 + i) for i in range(3)]
        for s in make_extra:
            result(s, self.w.sem1, 8.5, 8.5)
        select(make_extra[0], self.mid)
        by = {b["band"]: b for b in self.get("cgpa-vs-placement")["bands"]}
        self.assertEqual((by["8–9"]["students"], by["8–9"]["placed"], by["8–9"]["selection_rate"]), (4, 2, 50.0))

    def test_attendance_vs_cgpa_has_no_identifiers(self):
        sess = ClassSession.objects.create(subject=self.w.s1, batch=self.w.batch, faculty=self.w.faculty, date=past(2), start_time="09:00")
        sess2 = ClassSession.objects.create(subject=self.w.s1, batch=self.w.batch, faculty=self.w.faculty, date=past(1), start_time="09:00")
        for n, s in self.st.items():
            for ses, stt in ((sess, "PRESENT"), (sess2, "PRESENT" if n <= 3 else "ABSENT")):
                AttendanceRecord.objects.create(session=ses, student=s, status=stt)
        d = self.get("attendance-vs-cgpa")
        self.assertEqual(d["n"], 4)
        self.assertTrue(all(set(p) == {"attendance", "cgpa"} for p in d["points"]))
        raw = str(d)
        for n in range(1, 5):
            self.assertNotIn(f"EN000{n}", raw)
        self.assertIsNotNone(d["correlation"])

    def test_semester_trends_and_cohorts(self):
        for n, s in self.st.items():
            result(s, self.w.sem2, 7.0 + n * 0.1, 7.0)
        t = self.get("semester-trends")
        sem = {x["semester"]: x for x in t["semesters"]}
        self.assertEqual(sem[1]["avg_sgpa"], 7.25)
        self.assertEqual(sem[2]["delta_vs_previous"], round(7.25 - 7.25, 2))
        self.assertEqual(sem[1]["pass_rate"], 100.0)
        self.assertEqual(t["cohorts"][0]["admission_year"], 2024)
        self.assertEqual(len(t["cohorts"][0]["series"]), 2)

    def test_faculty_is_pinned_to_own_department(self):
        dept, sem, studs = second_department()
        for s in studs:
            result(s, sem, 9, 9)
        admin_all = self.get("departments")
        self.assertEqual({r["label"] for r in admin_all}, {"Engineering", "Management"})
        only_mgt = self.get("departments", qs=f"?department={dept.id}")
        self.assertEqual([r["label"] for r in only_mgt], ["Management"])
        fac = self.get("departments", client=self.faculty_c, qs=f"?department={dept.id}")  # tries to peek at another dept
        self.assertEqual([r["label"] for r in fac], ["Engineering"])
        self.assertEqual(self.admin_c.get("/api/v1/analytics/departments/?department=99999").status_code, 400)

    def test_overview(self):
        o = self.get("overview")
        self.assertEqual((o["students"], o["placed"], o["placement_rate"], o["open_drives"]), (4, 2, 50.0, 3))
