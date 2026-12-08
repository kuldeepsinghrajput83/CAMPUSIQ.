import { useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useAsync from "../../hooks/useAsync";
import { adminService } from "../../services/adminService";
import { errMsg, fmt } from "../../utils/errors";
import { AdminAiInsights } from "../../components/AiInsights";
import StatCard from "../../components/ui/StatCard";
import DataTable from "../../components/ui/DataTable";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";

const Section = ({ id, title, children }) => (
  <section id={id} className="scroll-mt-20 space-y-3"><h2 className="text-lg font-semibold text-slate-900">{title}</h2>{children}</section>
);

function ImportPanel({ onImported }) {
  const fileRef = useRef(null);
  const [file, setFile] = useState(null);
  const [dry, setDry] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [report, setReport] = useState(null);

  const run = async () => {
    setBusy(true); setError(""); setReport(null);
    try {
      const r = await adminService.importStudents(file, dry);
      setReport(r);
      if (!r.dry_run && r.created) onImported();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };
  const downloadCredentials = () => {
    const rows = report.created_students.filter((s) => s.temp_password);
    const csv = ["enrollment_no,temporary_password", ...rows.map((s) => `${s.enrollment_no},${s.temp_password}`)].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "student-credentials.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-sm text-slate-600">
        Required columns: <code className="rounded bg-slate-100 px-1">enrollment_no, first_name, email, department_code, branch_code, course_code, admission_year, academic_year, current_semester</code>.
        Optional: <code className="rounded bg-slate-100 px-1">last_name, phone, password, status</code>.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setReport(null); }} className="text-sm" />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={dry} onChange={(e) => setDry(e.target.checked)} />Validate only (dry run)</label>
        <button onClick={run} disabled={!file || busy} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Processing…" : dry ? "Validate CSV" : "Import students"}</button>
      </div>
      {error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{error}</p>}
      {report && (
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-3">
            <StatCard label="Rows" value={report.total_rows} tone="slate" />
            <StatCard label={report.dry_run ? "Valid" : "Created"} value={report.created} tone="emerald" />
            <StatCard label="Failed" value={report.failed} tone={report.failed ? "rose" : "emerald"} />
          </div>
          {!report.dry_run && report.created_students.some((s) => s.temp_password) && (
            <div className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
              Temporary passwords were generated and are shown only once. Students must change them at first login.
              <button onClick={downloadCredentials} className="ml-2 font-medium underline">Download credentials CSV</button>
            </div>
          )}
          {report.errors.length > 0 && (
            <DataTable rowKey="row" rows={report.errors.map((e) => ({ ...e, message: Object.entries(e.errors).map(([k, v]) => `${k}: ${[].concat(v).join(", ")}`).join(" | ") }))}
              searchKeys={["enrollment_no", "message"]} pageSize={8}
              columns={[{ key: "row", header: "CSV row" }, { key: "enrollment_no", header: "Enrollment" }, { key: "message", header: "Problems", render: (r) => <span className="whitespace-normal">{r.message}</span> }]} />
          )}
        </div>
      )}
    </div>
  );
}

export default function AdminDashboard() {
  const dash = useAsync(adminService.dashboard, []);
  const [ranking, setRanking] = useState({ busy: false, msg: "", error: "" });

  const recompute = async () => {
    setRanking({ busy: true, msg: "", error: "" });
    try {
      const r = await adminService.recomputeRankings();
      setRanking({ busy: false, msg: `Run #${r.run_id} complete: ${r.students_ranked} students ranked.`, error: "" });
      dash.reload();
    } catch (e) { setRanking({ busy: false, msg: "", error: errMsg(e) }); }
  };

  if (dash.loading) return <LoadingState label="Loading dashboard…" />;
  if (dash.error) return <ErrorState error={dash.error} onRetry={dash.reload} />;
  const d = dash.data;
  const att = d.attendance_overview;
  const last = d.ranking.last_run;

  return (
    <>
      <Section id="overview" title="Overview">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <StatCard label="Active students" value={d.totals.students} tone="indigo" />
          <StatCard label="Faculty" value={d.totals.faculty} tone="sky" />
          <StatCard label="Departments" value={d.totals.departments} tone="emerald" />
          <StatCard label="Branches" value={d.totals.branches} tone="amber" />
        </div>
        <DataTable rowKey="department_id" rows={d.department_stats} searchKeys={["department", "code"]} pageSize={6} emptyTitle="No departments yet"
          columns={[{ key: "code", header: "Code" }, { key: "department", header: "Department" }, { key: "students", header: "Students" }, { key: "faculty", header: "Faculty" }]} />
      </Section>

      <AdminAiInsights />

      <Section id="branches" title="Branch-wise students and average CGPA">
        {d.branch_stats.length ? (
          <div className="h-80 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={d.branch_stats} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="branch" tick={{ fontSize: 12 }} />
                <YAxis yAxisId="l" allowDecimals={false} />
                <YAxis yAxisId="r" orientation="right" domain={[0, 10]} />
                <Tooltip />
                <Legend />
                <Bar yAxisId="l" dataKey="students" name="Students" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                <Bar yAxisId="r" dataKey="avg_cgpa" name="Avg CGPA" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : <EmptyState title="No branches yet" />}
      </Section>

      <Section id="attendance" title="Attendance overview">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
          <StatCard label="Overall attendance" value={att.overall_percentage === null ? "—" : `${att.overall_percentage}%`} tone="emerald" />
          <StatCard label="Records marked" value={att.records} tone="slate" />
          <StatCard label="Sessions (30 days)" value={att.sessions_last_30_days} tone="sky" />
        </div>
        <DataTable rowKey="branch_id" rows={att.branches} searchKeys={["branch"]} pageSize={6} emptyTitle="No attendance recorded yet"
          columns={[{ key: "branch", header: "Branch" }, { key: "present", header: "Present" }, { key: "absent", header: "Absent" }, { key: "leave", header: "Leave" }, { key: "percentage", header: "Attendance", render: (r) => r.percentage === null ? "—" : `${r.percentage}%` }]} />
      </Section>

      <Section id="import" title="Bulk student import (CSV)"><ImportPanel onImported={dash.reload} /></Section>

      <Section id="rankings" title="Rankings">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-sm text-slate-600">
            {last ? <>Last run #{last.id} · {new Date(last.started_at).toLocaleString()} · {last.students_ranked} students · scopes: {last.scopes.join(", ")}</> : "Rankings have not been computed yet."}
            <p className="text-xs text-slate-400">Ranks use the latest CGPA (semester scope uses SGPA). Ties share a rank.</p>
          </div>
          <button onClick={recompute} disabled={ranking.busy} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60">{ranking.busy ? "Recalculating…" : "Recalculate rankings"}</button>
        </div>
        {ranking.msg && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">{ranking.msg}</p>}
        {ranking.error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{ranking.error}</p>}
      </Section>
    </>
  );
}
