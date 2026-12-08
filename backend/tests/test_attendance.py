from datetime import time

from django.test import override_settings

from attendance import services
from attendance.models import AttendanceCorrection, AttendanceRecord, ClassSession

from .base import BaseAPITest, YEAR, enroll, make_student, past


class AttendanceTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.a = make_student(self.w, 1)
        self.b = make_student(self.w, 2)
        for s in (self.a, self.b):
            enroll(s, self.w.s1)
        self.url = "/api/v1/attendance/sessions/"

    def mark(self, days_ago, a_status, b_status="PRESENT", start="09:00", client=None):
        body = {"subject": self.w.s1.id, "batch": self.w.batch.id, "date": str(past(days_ago)), "start_time": start,
                "records": [{"student": self.a.id, "status": a_status}, {"student": self.b.id, "status": b_status}]}
        return (client or self.faculty_c).post(self.url, body, format="json")

    def test_percentage_excludes_leave_by_default(self):
        for d, st in ((3, "PRESENT"), (2, "ABSENT"), (1, "APPROVED_LEAVE")):
            self.assertEqual(self.mark(d, st).status_code, 201)
        o = services.student_overall(self.a)
        self.assertEqual((o["total"], o["present"], o["absent"], o["leave"]), (3, 1, 1, 1))
        self.assertEqual(o["percentage"], 50.0)
        self.assertEqual(services.student_overall(self.b)["percentage"], 100.0)

    @override_settings(ATTENDANCE_LEAVE_COUNTS_AS_PRESENT=True)
    def test_percentage_leave_counts_as_present_when_configured(self):
        for d, st in ((3, "PRESENT"), (2, "ABSENT"), (1, "APPROVED_LEAVE")):
            self.mark(d, st)
        self.assertEqual(services.student_overall(self.a)["percentage"], 66.67)

    def test_no_sessions_gives_null_percentage(self):
        self.assertIsNone(services.student_overall(self.a)["percentage"])

    def test_subject_monthly_daily_and_report_aggregations(self):
        self.mark(3, "PRESENT")
        self.mark(2, "ABSENT")
        c = self.as_user(self.a.user)
        subj = c.get("/api/v1/attendance/me/summary/").data["subjects"]
        self.assertEqual((subj[0]["subject_code"], subj[0]["percentage"]), ("MA101", 50.0))
        self.assertEqual(sum(m["total"] for m in c.get("/api/v1/attendance/me/monthly/").data), 2)
        self.assertEqual(len(c.get("/api/v1/attendance/me/daily/").data), 2)
        rep = self.faculty_c.get(f"/api/v1/attendance/reports/subject/?subject={self.w.s1.id}&batch={self.w.batch.id}").data
        by = {r["enrollment_no"]: r for r in rep}
        self.assertTrue(by["EN0001"]["below_threshold"])
        self.assertFalse(by["EN0002"]["below_threshold"])
        ov = self.admin_c.get("/api/v1/attendance/reports/overview/").data
        self.assertEqual(ov[0]["percentage"], 75.0)

    def test_session_validation(self):
        self.assertEqual(self.mark(-1, "PRESENT").status_code, 400)           # future date
        self.assertEqual(self.mark(1, "PRESENT").status_code, 201)
        self.assertEqual(self.mark(1, "PRESENT").status_code, 400)            # duplicate session
        bad = {"subject": self.w.s1.id, "batch": self.w.batch.id, "date": str(past(2)), "start_time": "09:00",
               "records": [{"student": self.a.id, "status": "PRESENT"}]}      # incomplete roster
        self.assertEqual(self.faculty_c.post(self.url, bad, format="json").status_code, 400)
        bad["records"] = [{"student": self.a.id, "status": "LATE"}, {"student": self.b.id, "status": "PRESENT"}]
        self.assertEqual(self.faculty_c.post(self.url, bad, format="json").status_code, 400)

    def test_only_assigned_faculty_can_mark(self):
        self.assertEqual(self.mark(1, "PRESENT", client=self.as_user(self.w.faculty2.user)).status_code, 403)
        self.assertEqual(self.mark(1, "PRESENT", client=self.admin_c).status_code, 403)

    def test_session_records_patch(self):
        sid = self.mark(1, "ABSENT").data["id"]
        r = self.faculty_c.patch(f"{self.url}{sid}/records/", {"records": [{"student": self.a.id, "status": "PRESENT"}]}, format="json")
        self.assertEqual((r.status_code, r.data["changed"]), (200, 1))
        self.assertEqual(self.as_user(self.w.faculty2.user).patch(f"{self.url}{sid}/records/", {"records": [{"student": self.a.id, "status": "ABSENT"}]}, format="json").status_code, 404)

    def _record(self, student, days_ago):
        return AttendanceRecord.objects.get(student=student, session__date=past(days_ago))

    def test_correction_workflow_approve(self):
        self.mark(2, "ABSENT")
        rec = self._record(self.a, 2)
        c = self.as_user(self.a.user)
        body = {"record": rec.id, "requested_status": "PRESENT", "reason": "I was present, in the lab."}
        r = c.post("/api/v1/attendance/corrections/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(c.post("/api/v1/attendance/corrections/", body, format="json").status_code, 400)  # pending exists
        cid = r.data["id"]
        # unassigned faculty cannot see or review it
        other = self.as_user(self.w.faculty2.user)
        self.assertEqual(other.get("/api/v1/attendance/corrections/").data["count"], 0)
        self.assertEqual(other.post(f"/api/v1/attendance/corrections/{cid}/review/", {"decision": "APPROVE"}, format="json").status_code, 403)
        # student cannot review own request
        self.assertEqual(c.post(f"/api/v1/attendance/corrections/{cid}/review/", {"decision": "APPROVE"}, format="json").status_code, 403)
        # assigned faculty approves
        r = self.faculty_c.post(f"/api/v1/attendance/corrections/{cid}/review/", {"decision": "APPROVE", "note": "ok"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "APPROVED"))
        rec.refresh_from_db()
        self.assertEqual(rec.status, "PRESENT")
        self.assertEqual(services.student_overall(self.a)["percentage"], 100.0)
        self.assertEqual(self.faculty_c.post(f"/api/v1/attendance/corrections/{cid}/review/", {"decision": "REJECT"}, format="json").status_code, 400)
        self.assertTrue(c.get("/api/v1/dashboard/student/").data["notifications"])

    def test_correction_reject_keeps_status(self):
        self.mark(2, "ABSENT")
        rec = self._record(self.a, 2)
        cid = services.request_correction(self.a.user, rec.id, "PRESENT", "Medical certificate attached.").id
        r = self.admin_c.post(f"/api/v1/attendance/corrections/{cid}/review/", {"decision": "REJECT", "note": "no proof"}, format="json")
        self.assertEqual(r.data["status"], "REJECTED")
        rec.refresh_from_db()
        self.assertEqual(rec.status, "ABSENT")

    def test_correction_rules(self):
        self.mark(40, "ABSENT")
        self.mark(2, "ABSENT")
        c = self.as_user(self.a.user)
        old = self._record(self.a, 40)
        self.assertEqual(c.post("/api/v1/attendance/corrections/", {"record": old.id, "requested_status": "PRESENT", "reason": "long enough reason"}, format="json").status_code, 400)
        fresh = self._record(self.a, 2)
        self.assertEqual(c.post("/api/v1/attendance/corrections/", {"record": fresh.id, "requested_status": "ABSENT", "reason": "long enough reason"}, format="json").status_code, 400)  # same status
        self.assertEqual(c.post("/api/v1/attendance/corrections/", {"record": fresh.id, "requested_status": "PRESENT", "reason": "short"}, format="json").status_code, 400)
        theirs = self._record(self.b, 2)  # someone else's record
        self.assertEqual(c.post("/api/v1/attendance/corrections/", {"record": theirs.id, "requested_status": "ABSENT", "reason": "long enough reason"}, format="json").status_code, 404)
        self.assertEqual(AttendanceCorrection.objects.count(), 0)

    def test_student_records_endpoint_is_own_only(self):
        self.mark(2, "ABSENT")
        rows = self.as_user(self.a.user).get("/api/v1/attendance/me/records/?status=ABSENT").data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], self._record(self.a, 2).id)

    def test_faculty_dashboard_low_attendance_alert(self):
        self.mark(3, "ABSENT")
        self.mark(2, "ABSENT")
        d = self.faculty_c.get("/api/v1/dashboard/faculty/").data
        self.assertEqual([a["enrollment_no"] for a in d["low_attendance_alerts"]], ["EN0001"])
        self.assertEqual(d["assigned_students"], 2)
