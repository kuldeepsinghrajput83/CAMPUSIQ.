from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from academics import services as acad
from audit.models import Notification
from audit.services import notify
from messaging import services
from messaging.models import EmailOutbox

from .base import BaseAPITest, assessments, enroll, make_student, past
from .helpers2 import drive, result, select
from .test_ai import sessions


class ClassificationTests(BaseAPITest):
    def test_classify(self):
        self.assertEqual(services.classify("Semester 3 result published"), "RESULT")
        self.assertEqual(services.classify("Placement update: shortlisted"), "PLACEMENT")
        self.assertEqual(services.classify("Low attendance alert: MA101"), "LOW_ATTENDANCE")
        self.assertEqual(services.classify("At-risk alert: EN1 is now HIGH risk"), "RISK")
        self.assertIsNone(services.classify("Marked absent"))
        self.assertIsNone(services.classify("Application submitted"))


class OutboxTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)

    def test_enabled_kind_is_queued_with_link_and_name(self):
        notify(self.s.user, "Semester 1 result published", "SGPA 8.14, CGPA 8.14.", "SUCCESS")
        row = EmailOutbox.objects.get()
        self.assertEqual((row.to_email, row.kind, row.status), ("s1@example.com", "RESULT", "PENDING"))
        self.assertIn("Hello Stu1", row.body)
        self.assertIn("SGPA 8.14", row.body)
        self.assertIn("http://localhost:5173", row.body)
        self.assertTrue(row.subject.startswith("[CampusIQ] Semester 1"))
        self.assertEqual(row.notification.recipient_id, self.s.user_id)

    def test_disabled_kind_unmapped_title_and_missing_email_are_not_queued(self):
        notify(self.s.user, "Marked absent", "x")
        notify(self.s.user, "At-risk alert: x", "x")  # RISK not enabled by default
        self.s.user.email = ""
        self.s.user.save()
        notify(self.s.user, "Semester 2 result published", "x")
        self.assertEqual(EmailOutbox.objects.count(), 0)
        with override_settings(EMAIL_NOTIFY_KINDS=["RISK"]):
            self.s.user.email = "s1@example.com"
            self.s.user.save()
            notify(self.s.user, "At-risk alert: x", "x")
            self.assertEqual(EmailOutbox.objects.count(), 1)

    def test_inactive_user_gets_no_email(self):
        self.s.user.is_active = False
        self.s.user.save()
        notify(self.s.user, "Semester 1 result published", "x")
        self.assertEqual(EmailOutbox.objects.count(), 0)

    def test_send_pending_delivers_and_marks_sent(self):
        notify(self.s.user, "Semester 1 result published", "SGPA 8.14")
        out = services.send_pending()
        self.assertEqual((out["sent"], out["failed"]), (1, 0))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["s1@example.com"])
        row = EmailOutbox.objects.get()
        self.assertEqual(row.status, "SENT")
        self.assertIsNotNone(row.sent_at)
        self.assertEqual(services.send_pending()["attempted"], 0)  # not sent twice

    def test_failures_back_off_then_fail_permanently(self):
        notify(self.s.user, "Semester 1 result published", "x")
        with patch("messaging.services.send_mail", side_effect=OSError("smtp down")):
            services.send_pending()
            row = EmailOutbox.objects.get()
            self.assertEqual((row.status, row.attempts), ("PENDING", 1))
            self.assertGreater(row.next_attempt_at, timezone.now() + timedelta(minutes=1))
            self.assertIn("smtp down", row.last_error)
            self.assertEqual(services.send_pending()["attempted"], 0)  # still backing off
            for _ in range(4):
                EmailOutbox.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))
                services.send_pending()
        row.refresh_from_db()
        self.assertEqual((row.status, row.attempts), ("FAILED", 5))
        self.assertEqual(len(mail.outbox), 0)

    def test_sync_mode_sends_after_commit(self):
        with override_settings(EMAIL_SEND_SYNC=True), self.captureOnCommitCallbacks(execute=True):
            notify(self.s.user, "Semester 1 result published", "x")
        self.assertEqual((len(mail.outbox), EmailOutbox.objects.get().status), (1, "SENT"))

    def test_end_to_end_result_publication_emails_the_student(self):
        for sub in (self.w.s1, self.w.s2):
            enroll(self.s, sub)  # enrol in every subject first: Part 1 publishes a result as soon as all *enrolled* subjects have marks
        for sub, (i, e) in {self.w.s1: (25, 60), self.w.s2: (20, 45)}.items():
            ai, ae = assessments(self.w, sub)
            for ass, m in ((ai, i), (ae, e)):
                acad.bulk_enter_results(self.w.faculty.user, ass, [{"student": self.s.id, "marks_obtained": Decimal(m), "is_absent": False}])
        row = EmailOutbox.objects.get(kind="RESULT")
        self.assertIn("SGPA 8.14", row.body)
        services.send_pending()
        self.assertIn("result published", mail.outbox[0].subject)

    def test_end_to_end_placement_shortlist_emails_the_student(self):
        result(self.s, self.w.sem1, 8, 8)
        d = drive(self.w)
        from placements import services as ps
        app = ps.apply_to_drive(self.s, d)
        self.assertEqual(EmailOutbox.objects.count(), 0)  # "Application submitted" is not an emailed kind
        self.faculty_c.post("/api/v1/placements/applications/bulk-status/", {"applications": [app.id], "status": "SHORTLISTED", "remarks": "Round 1 at 10am"}, format="json")
        row = EmailOutbox.objects.get(kind="PLACEMENT")
        self.assertIn("shortlisted", row.subject)
        self.assertIn("Round 1 at 10am", row.body)

    def test_risk_alert_email_goes_to_faculty_when_enabled(self):
        from ai_engine import services as ai
        from academics.models import Backlog
        enroll(self.s, self.w.s3)
        sessions(self.w, self.w.s3, {self.s: ["PRESENT"] * 2 + ["ABSENT"] * 4})
        for sub in (self.w.s1, self.w.s2, self.w.s3):
            Backlog.objects.create(student=self.s, subject=sub, semester=sub.semester, failed_academic_year="2024-25")
        with override_settings(EMAIL_NOTIFY_KINDS=["RISK"]):
            ai.scan_all()
        to = set(EmailOutbox.objects.filter(kind="RISK").values_list("to_email", flat=True))
        self.assertEqual(to, {"f@example.com", "a@example.com"})


class LowAttendanceTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)
        self.good = make_student(self.w, 2)
        enroll(self.s, self.w.s1)
        enroll(self.good, self.w.s1)
        sessions(self.w, self.w.s1, {self.s: ["PRESENT"] * 2 + ["ABSENT"] * 4, self.good: ["PRESENT"] * 6})

    def test_alert_created_once_per_cooldown_and_emailed(self):
        self.assertEqual(services.queue_low_attendance_alerts(), 1)
        n = Notification.objects.get(title__startswith="Low attendance alert")
        self.assertEqual(n.recipient_id, self.s.user_id)
        self.assertIn("33%", n.message)
        self.assertEqual(services.queue_low_attendance_alerts(), 0)  # dedupe inside cooldown
        Notification.objects.update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual(services.queue_low_attendance_alerts(), 1)
        self.assertEqual(EmailOutbox.objects.filter(kind="LOW_ATTENDANCE", to_email="s1@example.com").count(), 2)
        self.assertFalse(EmailOutbox.objects.filter(to_email="s2@example.com").exists())

    def test_too_few_sessions_do_not_alert(self):
        with override_settings(LOW_ATTENDANCE_MIN_SESSIONS=10):
            self.assertEqual(services.queue_low_attendance_alerts(), 0)


class OpsApiAndCommandTests(BaseAPITest):
    def test_outbox_api_is_admin_only_and_retry_works(self):
        s = make_student(self.w, 1)
        notify(s.user, "Semester 1 result published", "x")
        EmailOutbox.objects.update(status="FAILED", attempts=5)
        self.assertEqual(self.as_user(s.user).get("/api/v1/messaging/outbox/").status_code, 403)
        self.assertEqual(self.faculty_c.get("/api/v1/messaging/outbox/").status_code, 403)
        r = self.admin_c.get("/api/v1/messaging/outbox/?status=FAILED").data
        self.assertEqual((r["count"], r["counts"]["FAILED"]), (1, 1))
        self.assertEqual(self.admin_c.get("/api/v1/messaging/outbox/?status=NOPE").status_code, 400)
        self.assertEqual(self.admin_c.post("/api/v1/messaging/outbox/retry-failed/").data["requeued"], 1)
        self.assertEqual(EmailOutbox.objects.get().status, "PENDING")

    def test_test_email_endpoint(self):
        r = self.admin_c.post("/api/v1/messaging/test-email/")
        self.assertEqual((r.status_code, r.data["sent_to"]), (200, "a@example.com"))
        self.assertEqual(mail.outbox[0].subject, "[CampusIQ] Test email")
        with patch("messaging.views.send_mail", side_effect=OSError("secret-host:25 refused")):
            r = self.admin_c.post("/api/v1/messaging/test-email/")
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("secret-host", str(r.data))  # no infrastructure details leak to the client
        self.assertEqual(self.faculty_c.post("/api/v1/messaging/test-email/").status_code, 403)

    def test_management_commands_run(self):
        from django.core.management import call_command
        s = make_student(self.w, 1)
        notify(s.user, "Semester 1 result published", "x")
        call_command("send_emails", verbosity=0)
        call_command("queue_low_attendance_alerts", verbosity=0)
        call_command("run_worker", "--once", verbosity=0)
        self.assertEqual(EmailOutbox.objects.get().status, "SENT")


class HealthTests(BaseAPITest):
    def test_health_is_public_and_minimal(self):
        from rest_framework.test import APIClient
        r = APIClient().get("/api/v1/health/")
        self.assertEqual((r.status_code, r.json()), (200, {"status": "ok"}))
        self.assertEqual(APIClient().post("/api/v1/health/").status_code, 405)
