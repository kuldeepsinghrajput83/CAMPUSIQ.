import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { useAuth } from "../../context/AuthContext";
import useAsync from "../../hooks/useAsync";
import { analyticsService as svc } from "../../services/analyticsService";
import { placementService } from "../../services/placementService";
import StatCard from "../../components/ui/StatCard";
import DataTable from "../../components/ui/DataTable";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";
import { inputCls } from "../../components/ui/ModalForm";

const COLORS = ["#4f46e5", "#10b981", "#f59e0b", "#ef4444", "#0ea5e9", "#8b5cf6"];

const ChartCard = ({ title, note, empty, children }) => (
  <section className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
    <h2 className="font-semibold text-slate-900">{title}</h2>
    {note && <p className="text-xs text-slate-500">{note}</p>}
    {empty ? <EmptyState title="Not enough data" description="Groups smaller than the privacy threshold are hidden." /> : <div className="h-72">{children}</div>}
  </section>
);

export default function AnalyticsDashboard() {
  const { user } = useAuth();
  const isAdmin = user.role === "ADMIN";
  const [dept, setDept] = useState("");
  const departments = useAsync(() => (isAdmin ? placementService.departments() : Promise.resolve([])), [isAdmin]);
  const data = useAsync(async () => {
    const [overview, depts, branches, packages, cgpa, att, trends] = await Promise.all([
      svc.overview(dept), svc.departments(dept), svc.branches(dept), svc.packages(dept), svc.cgpaVsPlacement(dept), svc.attendanceVsCgpa(dept), svc.semesterTrends(dept),
    ]);
    return { overview, depts, branches, packages, cgpa, att, trends };
  }, [dept]);

  const header = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-xl font-bold text-slate-900">Placement & academic analytics</h1>
        <p className="text-xs text-slate-500">Aggregated and anonymised. {isAdmin ? "" : "Showing your department only."}</p></div>
      {isAdmin && (
        <select value={dept} onChange={(e) => setDept(e.target.value)} className={`${inputCls} max-w-56`} aria-label="Department filter">
          <option value="">All departments</option>{(departments.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      )}
    </div>
  );
  if (data.loading) return <>{header}<LoadingState label="Crunching analytics…" /></>;
  if (data.error) return <>{header}<ErrorState error={data.error} onRetry={data.reload} /></>;
  const { overview, depts, branches, packages, cgpa, att, trends } = data.data;

  const branchRows = branches.filter((b) => !b.suppressed);
  const cgpaRows = cgpa.bands.filter((b) => !b.suppressed);
  const attBands = att.bands.filter((b) => !b.suppressed);
  const years = trends.cohorts.map((c) => c.admission_year);
  const trendRows = [...new Set(trends.cohorts.flatMap((c) => c.series.map((s) => s.semester)))].sort((a, b) => a - b)
    .map((sem) => Object.fromEntries([["semester", sem], ...trends.cohorts.map((c) => [String(c.admission_year), c.series.find((s) => s.semester === sem)?.avg_sgpa ?? null])]));
  const corr = (v) => (v === null ? "n/a" : v.toFixed(2));

  return (
    <>
      {header}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <StatCard label="Students" value={overview.students} tone="indigo" />
        <StatCard label="Placed" value={overview.placed} tone="emerald" />
        <StatCard label="Placement rate" value={overview.placement_rate === null ? "—" : `${overview.placement_rate}%`} tone="sky" />
        <StatCard label="Avg package" value={overview.average_package === null ? "—" : `${overview.average_package} LPA`} tone="amber" />
        <StatCard label="Open drives" value={overview.open_drives} tone="slate" />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard title="Branch-wise placement rate" empty={!branchRows.length}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={branchRows} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="label" tick={{ fontSize: 11 }} /><YAxis unit="%" domain={[0, 100]} />
              <Tooltip formatter={(v, n) => (n === "Placement rate" ? `${v}%` : v)} /><Legend />
              <Bar dataKey="placement_rate" name="Placement rate" fill={COLORS[0]} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Package distribution" note={packages.suppressed ? "" : `Median ${packages.median} LPA · average ${packages.average} LPA · ${packages.placed} placed`} empty={packages.suppressed}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={packages.buckets} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="label" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} /><Tooltip />
              <Bar dataKey="count" name="Students" fill={COLORS[1]} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="CGPA vs selection rate" note={`Correlation (CGPA ↔ placed): ${corr(cgpa.correlation)} · n=${cgpa.n}`} empty={!cgpaRows.length}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={cgpaRows} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="band" /><YAxis unit="%" domain={[0, 100]} /><Tooltip /><Legend />
              <Bar dataKey="selection_rate" name="Selection rate %" fill={COLORS[2]} radius={[4, 4, 0, 0]} />
              <Bar dataKey="selection_rate_of_applicants" name="Of applicants %" fill={COLORS[4]} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Attendance vs CGPA" note={`Correlation: ${corr(att.correlation)} · n=${att.n} (anonymous points)`} empty={!att.points.length}>
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis type="number" dataKey="attendance" name="Attendance" unit="%" domain={[0, 100]} /><YAxis type="number" dataKey="cgpa" name="CGPA" domain={[0, 10]} /><ZAxis range={[50, 50]} />
              <Tooltip cursor={{ strokeDasharray: "3 3" }} /><Scatter data={att.points} fill={COLORS[0]} />
            </ScatterChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Average CGPA by attendance band" empty={!attBands.length}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={attBands} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="band" /><YAxis domain={[0, 10]} /><Tooltip />
              <Bar dataKey="avg_cgpa" name="Avg CGPA" fill={COLORS[5]} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Semester-over-semester cohort trend (avg SGPA)" note="One line per admission year." empty={!trendRows.length}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={trendRows} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="semester" tickFormatter={(v) => `Sem ${v}`} /><YAxis domain={[0, 10]} /><Tooltip /><Legend />
              {years.map((y, i) => <Line key={y} type="monotone" dataKey={String(y)} name={`${y} batch`} stroke={COLORS[i % COLORS.length]} strokeWidth={2} connectNulls />)}
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-slate-900">Department summary</h2>
        <DataTable rowKey="department_id" rows={depts} searchKeys={["label"]} pageSize={8}
          columns={[
            { key: "label", header: "Department" }, { key: "students", header: "Students" },
            { key: "placed", header: "Placed", render: (r) => (r.suppressed ? "hidden" : r.placed) },
            { key: "placement_rate", header: "Rate", render: (r) => (r.suppressed ? "hidden" : `${r.placement_rate}%`) },
            { key: "avg_package", header: "Avg LPA", render: (r) => r.avg_package ?? "—" }, { key: "highest_package", header: "Highest LPA", render: (r) => r.highest_package ?? "—" },
          ]} />
      </section>
    </>
  );
}
