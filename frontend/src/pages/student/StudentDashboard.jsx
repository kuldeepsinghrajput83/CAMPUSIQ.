import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useAsync from "../../hooks/useAsync";
import { studentService } from "../../services/studentService";
import { errMsg, fmt } from "../../utils/errors";
import DownloadPdfButton from "../../components/DownloadPdfButton";
import { StudentAiInsights } from "../../components/AiInsights";
import StatCard from "../../components/ui/StatCard";
import DataTable from "../../components/ui/DataTable";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";
import ModalForm, { Field, inputCls } from "../../components/ui/ModalForm";

const Section = ({ id, title, subtitle, action, children }) => (
  <section id={id} className="scroll-mt-24 space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 className="text-lg font-bold tracking-tight text-slate-900">{title}</h2>
        {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
      </div>
      {action}
    </div>
    {children}
  </section>
);

function initialsOf(name) {
  const parts = String(name || "S").trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || parts[0]?.[1] || "")).toUpperCase();
}

function CorrectionModal({ open, onClose, onDone }) {
  const records = useAsync(() => (open ? studentService.absentRecords() : Promise.resolve([])), [open]);
  const [form, setForm] = useState({ record: "", requested_status: "PRESENT", reason: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      await studentService.requestCorrection({ ...form, record: Number(form.record) });
      setForm({ record: "", requested_status: "PRESENT", reason: "" });
      onDone();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <ModalForm
      open={open}
      title="Request attendance correction"
      onClose={onClose}
      onSubmit={submit}
      submitting={busy}
      error={error}
      submitLabel="Send request"
    >
      {records.loading ? (
        <LoadingState />
      ) : records.error ? (
        <ErrorState error={records.error} onRetry={records.reload} />
      ) : (
        <>
          <Field label="Class marked absent">
            <select required className={inputCls} value={form.record} onChange={set("record")}>
              <option value="">Select a class…</option>
              {(records.data || []).map((r) => (
                <option key={r.id} value={r.id}>
                  {r.date} · {r.subject_code} · {String(r.start_time).slice(0, 5)}
                </option>
              ))}
            </select>
          </Field>
          {!records.data?.length && <p className="text-sm text-slate-500">No absences found to correct.</p>}
          <Field label="Correct status to">
            <select className={inputCls} value={form.requested_status} onChange={set("requested_status")}>
              <option value="PRESENT">Present</option>
              <option value="APPROVED_LEAVE">Approved leave</option>
            </select>
          </Field>
          <Field label="Reason (min 10 characters)">
            <textarea
              required
              minLength={10}
              maxLength={500}
              rows={3}
              className={inputCls}
              value={form.reason}
              onChange={set("reason")}
            />
          </Field>
        </>
      )}
    </ModalForm>
  );
}

export default function StudentDashboard() {
  const dash = useAsync(studentService.dashboard, []);
  const corr = useAsync(studentService.corrections, []);
  const [open, setOpen] = useState(false);

  if (dash.loading) return <LoadingState label="Loading your CampusIQ dashboard…" />;
  if (dash.error) return <ErrorState error={dash.error} onRetry={dash.reload} />;
  const d = dash.data;
  const college = d.rankings.find((r) => r.scope === "COLLEGE");
  const lowAtt = d.attendance_percentage !== null && d.attendance_percentage < d.attendance_threshold;

  return (
    <>
      {/* Premium Student Identity Hero Card */}
      <section
        id="overview"
        className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-slate-900 via-indigo-950 to-violet-950 p-6 text-white shadow-xl shadow-indigo-950/15 sm:p-8"
      >
        <div className="pointer-events-none absolute -right-20 -top-20 h-64 w-64 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 left-1/3 h-64 w-64 rounded-full bg-violet-500/20 blur-3xl" />

        <div className="relative z-10 flex flex-col justify-between gap-6 md:flex-row md:items-center">
          <div className="flex items-start gap-4 sm:items-center">
            <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 text-2xl font-extrabold text-white shadow-lg shadow-indigo-500/30 ring-2 ring-white/20">
              {initialsOf(d.profile.name)}
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-2xl font-extrabold tracking-tight text-white sm:text-3xl">
                  {d.profile.name}
                </h1>
                <span className="rounded-lg border border-indigo-400/30 bg-indigo-500/20 px-2.5 py-1 font-mono text-xs font-semibold text-indigo-200 backdrop-blur">
                  {d.profile.enrollment_no}
                </span>
              </div>
              <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs font-medium text-indigo-100/90">
                <span className="rounded-full bg-white/10 px-3 py-1 backdrop-blur">
                  {d.profile.branch}
                </span>
                <span className="rounded-full bg-white/10 px-3 py-1 backdrop-blur">
                  Batch: {d.profile.batch}
                </span>
                <span className="rounded-full bg-emerald-400/20 px-3 py-1 text-emerald-200 ring-1 ring-emerald-400/30">
                  Semester {d.profile.current_semester}
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <DownloadPdfButton kind="transcript" variant="light">
              Transcript PDF
            </DownloadPdfButton>
            <DownloadPdfButton kind="resume" variant="light">
              Résumé PDF
            </DownloadPdfButton>
          </div>
        </div>
      </section>

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <StatCard label="CGPA" value={fmt(d.cgpa)} hint="Cumulative GPA" tone="indigo" />
        <StatCard label="Latest SGPA" value={fmt(d.sgpa)} hint={`Semester ${d.subject_marks_semester ?? d.profile.current_semester}`} tone="sky" />
        <StatCard
          label="College rank"
          tone="emerald"
          value={college ? `#${college.rank}` : "—"}
          hint={
            college
              ? `of ${college.group_size} · top ${fmt(100 - college.percentile, 0)}%${college.is_tied ? " (tied)" : ""}`
              : "Awaiting published results"
          }
        />
        <StatCard
          label="Attendance"
          tone={lowAtt ? "rose" : "emerald"}
          value={d.attendance_percentage === null ? "—" : `${d.attendance_percentage}%`}
          hint={lowAtt ? `Below ${d.attendance_threshold}% requirement` : `Requirement ${d.attendance_threshold}%`}
        />
        <StatCard label="Active backlogs" tone={d.backlog_count ? "rose" : "emerald"} value={d.backlog_count} hint={d.backlog_count ? "Clear in next attempt" : "All clear"} />
      </div>

      {d.rankings.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {d.rankings.map((r) => (
            <div
              key={`${r.scope}-${r.label}`}
              className="rounded-2xl border border-slate-200/80 bg-white p-4 text-sm shadow-sm transition hover:border-indigo-200 hover:shadow-md"
            >
              <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600">{r.label}</p>
              <p className="mt-1.5 text-lg font-bold text-slate-900">
                Rank #{r.rank} <span className="text-sm font-normal text-slate-500">of {r.group_size}</span>
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Percentile {fmt(r.percentile, 0)}
                {r.benchmark
                  ? ` · Avg ${fmt(r.benchmark.group_average)} (${r.benchmark.difference_from_average >= 0 ? "+" : ""}${fmt(r.benchmark.difference_from_average)})`
                  : " · Small group benchmark hidden"}
              </p>
            </div>
          ))}
        </div>
      )}

      <StudentAiInsights />

      <Section id="performance" title="Semester Improvement" subtitle="SGPA and cumulative CGPA progression across semesters">
        {d.semester_trend.length ? (
          <div className="h-72 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={d.semester_trend} margin={{ top: 8, right: 20, left: -10, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="semester" tickFormatter={(v) => `Sem ${v}`} stroke="#64748b" fontSize={12} />
                <YAxis domain={[0, 10]} stroke="#64748b" fontSize={12} />
                <Tooltip
                  contentStyle={{ borderRadius: "12px", border: "1px solid #e2e8f0", boxShadow: "0 10px 25px -5px rgba(15,23,42,0.1)" }}
                  formatter={(v) => Number(v).toFixed(2)}
                  labelFormatter={(v) => `Semester ${v}`}
                />
                <Legend />
                <Line type="monotone" dataKey="sgpa" name="SGPA" stroke="#4f46e5" strokeWidth={2.5} dot={{ r: 4 }} activeDot={{ r: 6 }} />
                <Line type="monotone" dataKey="cgpa" name="CGPA" stroke="#10b981" strokeWidth={2.5} dot={{ r: 4 }} activeDot={{ r: 6 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyState
            title="No published results yet"
            description="Your SGPA and CGPA progression chart appears once your semester marks are published by faculty."
          />
        )}
      </Section>

      <Section
        id="marks"
        title={`Subject-wise Marks${d.subject_marks_semester ? ` · Semester ${d.subject_marks_semester}` : ""}`}
        action={<DownloadPdfButton kind="transcript">Download transcript (PDF)</DownloadPdfButton>}
      >
        <DataTable
          rowKey="subject_id"
          searchKeys={["subject_code", "subject_name"]}
          emptyTitle="No marks entered yet"
          emptyDescription="Subject-wise internal & external marks appear here once faculty enters them."
          rows={d.subject_marks}
          columns={[
            { key: "subject_code", header: "Code", render: (r) => <span className="font-mono font-semibold text-indigo-700">{r.subject_code}</span> },
            { key: "subject_name", header: "Subject" },
            { key: "credits", header: "Credits" },
            { key: "internal_marks", header: "Internal", render: (r) => `${r.internal_marks}/${r.internal_max}` },
            { key: "external_marks", header: "External", render: (r) => `${r.external_marks}/${r.external_max}` },
            { key: "percent", header: "%", render: (r) => <span className="font-semibold">{r.percent}%</span> },
            { key: "grade", header: "Grade", filter: true, render: (r) => r.grade ?? "Pending" },
            {
              key: "passed",
              header: "Result",
              render: (r) =>
                r.passed === null ? (
                  <span className="text-slate-400">Pending</span>
                ) : r.passed ? (
                  <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">Pass</span>
                ) : (
                  <span className="rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700">Backlog</span>
                ),
            },
          ]}
        />
      </Section>

      <Section
        id="attendance"
        title="Attendance Corrections"
        action={
          <button
            onClick={() => setOpen(true)}
            className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm shadow-indigo-600/20 transition hover:bg-indigo-700"
          >
            Request correction
          </button>
        }
      >
        {corr.loading ? (
          <LoadingState />
        ) : corr.error ? (
          <ErrorState error={corr.error} onRetry={corr.reload} />
        ) : (
          <DataTable
            searchKeys={["subject_code"]}
            emptyTitle="No correction requests"
            emptyDescription="Marked absent by mistake? Click “Request correction” to notify your faculty."
            rows={corr.data}
            columns={[
              { key: "date", header: "Class date" },
              { key: "subject_code", header: "Subject" },
              { key: "current_status", header: "Current" },
              { key: "requested_status", header: "Requested" },
              { key: "status", header: "Status", filter: true },
              { key: "review_note", header: "Faculty note" },
            ]}
          />
        )}
      </Section>

      <Section id="notifications" title="Recent Notifications">
        {d.notifications.length ? (
          <ul className="divide-y divide-slate-100 rounded-2xl border border-slate-200/80 bg-white shadow-sm">
            {d.notifications.map((n) => (
              <li key={n.id} className={`px-5 py-3.5 transition hover:bg-slate-50/70 ${n.is_read ? "opacity-65" : ""}`}>
                <p className="text-sm font-semibold text-slate-900">{n.title}</p>
                <p className="mt-0.5 text-sm text-slate-600">{n.message}</p>
                <p className="mt-1 text-xs text-slate-400">{new Date(n.created_at).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="No notifications yet" description="Result updates, attendance alerts, and placement shortlists appear here." />
        )}
      </Section>

      <CorrectionModal
        open={open}
        onClose={() => setOpen(false)}
        onDone={() => {
          setOpen(false);
          corr.reload();
          dash.reload();
        }}
      />
    </>
  );
}
