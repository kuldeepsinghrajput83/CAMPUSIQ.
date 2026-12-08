import { useEffect, useState } from "react";
import useAsync from "../../hooks/useAsync";
import { facultyService } from "../../services/facultyService";
import { errMsg, fmt, today } from "../../utils/errors";
import { FacultyAiInsights } from "../../components/AiInsights";
import StatCard from "../../components/ui/StatCard";
import DataTable from "../../components/ui/DataTable";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";
import ModalForm, { Field, inputCls } from "../../components/ui/ModalForm";

const Section = ({ id, title, children }) => (
  <section id={id} className="scroll-mt-20 space-y-3"><h2 className="text-lg font-semibold text-slate-900">{title}</h2>{children}</section>
);

function AttendanceModal({ assignment, onClose, onDone }) {
  const [roster, setRoster] = useState({ loading: true, students: [], error: "" });
  const [status, setStatus] = useState({});
  const [meta, setMeta] = useState({ date: today(), start_time: "09:00", topic: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!assignment) return;
    setRoster({ loading: true, students: [], error: "" });
    facultyService.assignmentRoster(assignment.id)
      .then((d) => { setRoster({ loading: false, students: d.students, error: "" }); setStatus(Object.fromEntries(d.students.map((s) => [s.student_id, "PRESENT"]))); })
      .catch((e) => setRoster({ loading: false, students: [], error: errMsg(e) }));
  }, [assignment]);

  if (!assignment) return null;
  const markAll = (v) => setStatus(Object.fromEntries(roster.students.map((s) => [s.student_id, v])));
  const submit = async () => {
    setBusy(true); setError("");
    try {
      await facultyService.submitAttendance({
        subject: assignment.subject_id, batch: assignment.batch_id, ...meta,
        records: roster.students.map((s) => ({ student: s.student_id, status: status[s.student_id] })),
      });
      onDone();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <ModalForm open wide title={`Mark attendance · ${assignment.subject_code} · ${assignment.batch_name}`} onClose={onClose} onSubmit={submit} submitting={busy || roster.loading} error={error || roster.error} submitLabel="Save attendance">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Date"><input type="date" required max={today()} className={inputCls} value={meta.date} onChange={(e) => setMeta({ ...meta, date: e.target.value })} /></Field>
        <Field label="Start time"><input type="time" required className={inputCls} value={meta.start_time} onChange={(e) => setMeta({ ...meta, start_time: e.target.value })} /></Field>
        <Field label="Topic (optional)"><input maxLength={200} className={inputCls} value={meta.topic} onChange={(e) => setMeta({ ...meta, topic: e.target.value })} /></Field>
      </div>
      {roster.loading ? <LoadingState /> : !roster.students.length ? <EmptyState title="No enrolled students" description="Ask the admin to enrol the batch in this subject." /> : (
        <>
          <div className="flex gap-2 text-xs">
            <button type="button" onClick={() => markAll("PRESENT")} className="rounded border px-2 py-1">All present</button>
            <button type="button" onClick={() => markAll("ABSENT")} className="rounded border px-2 py-1">All absent</button>
          </div>
          <div className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200">
            {roster.students.map((s) => (
              <div key={s.student_id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                <span><b>{s.enrollment_no}</b> · {s.name}</span>
                <select value={status[s.student_id] || "PRESENT"} onChange={(e) => setStatus({ ...status, [s.student_id]: e.target.value })} className="rounded border border-slate-300 px-2 py-1">
                  <option value="PRESENT">Present</option><option value="ABSENT">Absent</option><option value="APPROVED_LEAVE">Approved leave</option>
                </select>
              </div>
            ))}
          </div>
        </>
      )}
    </ModalForm>
  );
}

function MarksModal({ assignment, onClose, onDone }) {
  const [assessments, setAssessments] = useState([]);
  const [aid, setAid] = useState("");
  const [creating, setCreating] = useState(false);
  const [newA, setNewA] = useState({ name: "", assessment_type: "INTERNAL", max_marks: "30" });
  const [roster, setRoster] = useState({ loading: false, students: [] });
  const [marks, setMarks] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadAssessments = () => facultyService.assessments(assignment.subject_id, assignment.batch_id).then((l) => setAssessments(l.filter((a) => a.academic_year === assignment.academic_year))).catch((e) => setError(errMsg(e)));
  useEffect(() => { if (assignment) { setAid(""); setError(""); loadAssessments(); } }, [assignment]); // eslint-disable-line
  useEffect(() => {
    if (!assignment || !aid) return;
    setRoster({ loading: true, students: [] });
    facultyService.assignmentRoster(assignment.id, aid).then((d) => {
      setRoster({ loading: false, students: d.students });
      setMarks(Object.fromEntries(d.students.map((s) => [s.student_id, { v: s.marks_obtained ?? "", absent: s.is_absent }])));
    }).catch((e) => { setRoster({ loading: false, students: [] }); setError(errMsg(e)); });
  }, [aid, assignment]);

  if (!assignment) return null;
  const current = assessments.find((a) => String(a.id) === String(aid));

  const create = async () => {
    setError("");
    try {
      const a = await facultyService.createAssessment({ ...newA, subject: assignment.subject_id, batch: assignment.batch_id, academic_year: assignment.academic_year });
      await loadAssessments(); setAid(String(a.id)); setCreating(false); setNewA({ name: "", assessment_type: "INTERNAL", max_marks: "30" });
    } catch (e) { setError(errMsg(e)); }
  };
  const submit = async () => {
    setBusy(true); setError("");
    try {
      const entries = roster.students.filter((s) => marks[s.student_id]?.absent || marks[s.student_id]?.v !== "")
        .map((s) => ({ student: s.student_id, is_absent: !!marks[s.student_id].absent, marks_obtained: marks[s.student_id].absent ? "0" : String(marks[s.student_id].v) }));
      if (!entries.length) throw new Error("Enter marks for at least one student.");
      await facultyService.submitMarks({ assessment: Number(aid), entries });
      onDone();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };

  return (
    <ModalForm open wide title={`Enter marks · ${assignment.subject_code} · ${assignment.batch_name}`} onClose={onClose} onSubmit={submit} submitting={busy} error={error} submitLabel="Save marks">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-48 flex-1"><Field label="Assessment">
          <select className={inputCls} value={aid} onChange={(e) => setAid(e.target.value)} required>
            <option value="">Select assessment…</option>
            {assessments.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.assessment_type.toLowerCase()}, max {a.max_marks})</option>)}
          </select></Field></div>
        <button type="button" onClick={() => setCreating((c) => !c)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">{creating ? "Cancel" : "+ New assessment"}</button>
      </div>
      {creating && (
        <div className="grid gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-4">
          <Field label="Name"><input className={inputCls} value={newA.name} onChange={(e) => setNewA({ ...newA, name: e.target.value })} placeholder="Mid-term 1" /></Field>
          <Field label="Type"><select className={inputCls} value={newA.assessment_type} onChange={(e) => setNewA({ ...newA, assessment_type: e.target.value })}><option value="INTERNAL">Internal</option><option value="EXTERNAL">External</option></select></Field>
          <Field label="Max marks"><input type="number" min="1" className={inputCls} value={newA.max_marks} onChange={(e) => setNewA({ ...newA, max_marks: e.target.value })} /></Field>
          <div className="flex items-end"><button type="button" onClick={create} disabled={!newA.name} className="w-full rounded-lg bg-slate-800 px-3 py-2 text-sm text-white disabled:opacity-50">Create</button></div>
        </div>
      )}
      {aid && (roster.loading ? <LoadingState /> : !roster.students.length ? <EmptyState title="No enrolled students" /> : (
        <div className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200">
          {roster.students.map((s) => (
            <div key={s.student_id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
              <span><b>{s.enrollment_no}</b> · {s.name}</span>
              <span className="flex items-center gap-3">
                <label className="flex items-center gap-1 text-xs text-slate-600"><input type="checkbox" checked={!!marks[s.student_id]?.absent} onChange={(e) => setMarks({ ...marks, [s.student_id]: { ...marks[s.student_id], absent: e.target.checked } })} />Absent</label>
                <input type="number" step="0.01" min="0" max={current?.max_marks} disabled={marks[s.student_id]?.absent} value={marks[s.student_id]?.v ?? ""} onChange={(e) => setMarks({ ...marks, [s.student_id]: { ...marks[s.student_id], v: e.target.value } })} placeholder={`/ ${current?.max_marks ?? ""}`} className="w-24 rounded border border-slate-300 px-2 py-1" />
              </span>
            </div>
          ))}
        </div>
      ))}
    </ModalForm>
  );
}

export default function FacultyDashboard() {
  const dash = useAsync(facultyService.dashboard, []);
  const students = useAsync(facultyService.myStudents, []);
  const pending = useAsync(facultyService.pendingCorrections, []);
  const [att, setAtt] = useState(null);
  const [mk, setMk] = useState(null);
  const [toast, setToast] = useState("");
  const [reviewErr, setReviewErr] = useState("");

  const done = (msg) => { setAtt(null); setMk(null); setToast(msg); dash.reload(); setTimeout(() => setToast(""), 4000); };
  const review = async (id, decision) => {
    setReviewErr("");
    try { await facultyService.reviewCorrection(id, decision); pending.reload(); dash.reload(); } catch (e) { setReviewErr(errMsg(e)); }
  };

  if (dash.loading) return <LoadingState label="Loading dashboard…" />;
  if (dash.error) return <ErrorState error={dash.error} onRetry={dash.reload} />;
  const d = dash.data;

  return (
    <>
      {toast && <p className="rounded-lg bg-emerald-50 px-4 py-2 text-sm text-emerald-800" role="status">{toast}</p>}
      <Section id="overview" title="Overview">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <StatCard label="Assigned students" value={d.assigned_students} tone="indigo" />
          <StatCard label="Sessions (30 days)" value={d.sessions_last_30_days} tone="sky" />
          <StatCard label="Pending corrections" value={d.pending_corrections} tone={d.pending_corrections ? "amber" : "emerald"} />
          <StatCard label="Students needing support" value={d.academic_support_alerts.length + d.low_attendance_alerts.length} tone="rose" hint="attendance + academic alerts" />
        </div>
      </Section>

      <FacultyAiInsights />

      <Section id="classes" title="My classes">
        <DataTable rows={d.assignments} searchKeys={["subject_code", "subject_name", "batch_name"]} emptyTitle="No assignments" emptyDescription="Ask the admin to assign you a subject and batch."
          columns={[
            { key: "subject_code", header: "Code" }, { key: "subject_name", header: "Subject" },
            { key: "batch_name", header: "Batch", filter: true }, { key: "academic_year", header: "Year", filter: true },
            { key: "actions", header: "Actions", render: (a) => (
              <span className="flex gap-2">
                <button onClick={() => setAtt(a)} className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-medium text-white">Attendance</button>
                <button onClick={() => setMk(a)} className="rounded-lg border border-indigo-600 px-3 py-1 text-xs font-medium text-indigo-700">Marks</button>
              </span>) },
          ]} />
      </Section>

      <Section id="corrections" title="Attendance correction requests">
        {reviewErr && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{reviewErr}</p>}
        {pending.loading ? <LoadingState /> : pending.error ? <ErrorState error={pending.error} onRetry={pending.reload} /> : (
          <DataTable rows={pending.data} searchKeys={["enrollment_no", "student_name", "subject_code"]} emptyTitle="No pending requests"
            columns={[
              { key: "enrollment_no", header: "Student" }, { key: "subject_code", header: "Subject" }, { key: "date", header: "Date" },
              { key: "current_status", header: "Now" }, { key: "requested_status", header: "Requested" }, { key: "reason", header: "Reason", render: (r) => <span className="block max-w-xs truncate" title={r.reason}>{r.reason}</span> },
              { key: "act", header: "", render: (r) => (
                <span className="flex gap-2">
                  <button onClick={() => review(r.id, "APPROVE")} className="rounded bg-emerald-600 px-2 py-1 text-xs text-white">Approve</button>
                  <button onClick={() => review(r.id, "REJECT")} className="rounded bg-rose-600 px-2 py-1 text-xs text-white">Reject</button>
                </span>) },
            ]} />
        )}
      </Section>

      <Section id="alerts" title="Academic support alerts">
        <div className="grid gap-4 lg:grid-cols-2">
          <div>
            <h3 className="mb-2 text-sm font-medium text-slate-600">Low attendance (&lt; {d.thresholds.attendance}%)</h3>
            <DataTable rows={d.low_attendance_alerts.map((a, i) => ({ ...a, id: `${a.student_id}-${a.subject}-${i}` }))} searchKeys={["enrollment_no", "name"]} pageSize={5} emptyTitle="No low-attendance students"
              columns={[{ key: "enrollment_no", header: "Student" }, { key: "name", header: "Name" }, { key: "subject", header: "Subject", filter: true }, { key: "percentage", header: "%", render: (r) => `${r.percentage}%` }]} />
          </div>
          <div>
            <h3 className="mb-2 text-sm font-medium text-slate-600">Low SGPA (&lt; {d.thresholds.sgpa}) or active backlogs</h3>
            <DataTable rows={d.academic_support_alerts} rowKey="student_id" searchKeys={["enrollment_no", "name"]} pageSize={5} emptyTitle="No academic alerts"
              columns={[{ key: "enrollment_no", header: "Student" }, { key: "name", header: "Name" }, { key: "latest_sgpa", header: "SGPA", render: (r) => fmt(r.latest_sgpa) }, { key: "active_backlogs", header: "Backlogs" }]} />
          </div>
        </div>
      </Section>

      <Section id="students" title="Assigned students">
        {students.loading ? <LoadingState /> : students.error ? <ErrorState error={students.error} onRetry={students.reload} /> : (
          <DataTable rows={students.data} searchKeys={["enrollment_no", "full_name", "email"]} emptyTitle="No students assigned"
            columns={[
              { key: "enrollment_no", header: "Enrollment" }, { key: "full_name", header: "Name" }, { key: "batch_name", header: "Batch", filter: true },
              { key: "current_semester", header: "Semester", filter: true }, { key: "status", header: "Status", filter: true }, { key: "email", header: "Email" },
            ]} />
        )}
      </Section>

      <AttendanceModal assignment={att} onClose={() => setAtt(null)} onDone={() => done("Attendance saved.")} />
      <MarksModal assignment={mk} onClose={() => setMk(null)} onDone={() => done("Marks saved. Semester results update automatically once all subjects have marks.")} />
    </>
  );
}
