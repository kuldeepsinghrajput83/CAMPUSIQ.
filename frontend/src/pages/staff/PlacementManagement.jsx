import { useEffect, useState } from "react";
import useAsync from "../../hooks/useAsync";
import { placementService } from "../../services/placementService";
import { growthService } from "../../services/growthService";
import { errMsg, fmt } from "../../utils/errors";
import DataTable from "../../components/ui/DataTable";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";
import Badge from "../../components/ui/Badge";
import ModalForm, { Field, inputCls } from "../../components/ui/ModalForm";

const EMPTY = { company: "", title: "", description: "", package_lpa: "", min_cgpa: "0", max_backlogs: "0", allowed_branches: [], department: "", academic_year: "", deadline: "", status: "DRAFT" };
const toLocal = (iso) => { const d = new Date(iso); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };

function DriveModal({ drive, onClose, onSaved }) {
  const companies = useAsync(placementService.companies, []);
  const branches = useAsync(placementService.branches, []);
  const departments = useAsync(placementService.departments, []);
  const [form, setForm] = useState(EMPTY);
  const [newCompany, setNewCompany] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  useEffect(() => {
    if (!drive) return;
    setError(""); setNewCompany("");
    setForm(drive.id ? { ...drive, deadline: toLocal(drive.deadline), department: drive.department ?? "", allowed_branches: drive.allowed_branches } : EMPTY);
  }, [drive]);
  if (!drive) return null;

  const toggleBranch = (id) => setForm((f) => ({ ...f, allowed_branches: f.allowed_branches.includes(id) ? f.allowed_branches.filter((b) => b !== id) : [...f.allowed_branches, id] }));
  const submit = async () => {
    setBusy(true); setError("");
    try {
      let company = form.company;
      if (newCompany.trim()) company = (await placementService.createCompany({ name: newCompany.trim() })).id;
      const body = { company: Number(company), title: form.title, description: form.description, package_lpa: form.package_lpa, min_cgpa: form.min_cgpa,
        max_backlogs: Number(form.max_backlogs), allowed_branches: form.allowed_branches, department: form.department ? Number(form.department) : null,
        academic_year: form.academic_year, deadline: new Date(form.deadline).toISOString(), status: form.status };
      if (drive.id) await placementService.updateDrive(drive.id, body); else await placementService.createDrive(body);
      onSaved();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };

  return (
    <ModalForm open wide title={drive.id ? "Edit drive" : "Create drive"} onClose={onClose} onSubmit={submit} submitting={busy} error={error}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Company *">
          <select className={inputCls} value={form.company} onChange={set("company")} required={!newCompany.trim()}>
            <option value="">Select…</option>{(companies.data || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label="…or add new company"><input className={inputCls} value={newCompany} onChange={(e) => setNewCompany(e.target.value)} placeholder="Company name" /></Field>
        <Field label="Role / title *"><input required className={inputCls} value={form.title} onChange={set("title")} /></Field>
        <Field label="Package (LPA) *"><input required type="number" step="0.01" min="0.01" className={inputCls} value={form.package_lpa} onChange={set("package_lpa")} /></Field>
        <Field label="Minimum CGPA"><input type="number" step="0.01" min="0" max="10" className={inputCls} value={form.min_cgpa} onChange={set("min_cgpa")} /></Field>
        <Field label="Max active backlogs"><input type="number" min="0" className={inputCls} value={form.max_backlogs} onChange={set("max_backlogs")} /></Field>
        <Field label="Academic year *"><input required pattern="\d{4}-\d{2}" placeholder="2025-26" className={inputCls} value={form.academic_year} onChange={set("academic_year")} /></Field>
        <Field label="Deadline *"><input required type="datetime-local" className={inputCls} value={form.deadline} onChange={set("deadline")} /></Field>
        <Field label="Department (optional)">
          <select className={inputCls} value={form.department} onChange={set("department")}><option value="">All departments</option>{(departments.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
        </Field>
        <Field label="Status">
          <select className={inputCls} value={form.status} onChange={set("status")}><option value="DRAFT">Draft (hidden)</option><option value="OPEN">Open</option><option value="CLOSED">Closed</option></select>
        </Field>
      </div>
      <fieldset>
        <legend className="mb-1 text-sm font-medium text-slate-700">Allowed branches <span className="font-normal text-slate-400">(none selected = all)</span></legend>
        <div className="flex flex-wrap gap-2">
          {(branches.data || []).map((b) => (
            <label key={b.id} className={`cursor-pointer rounded-full border px-3 py-1 text-xs ${form.allowed_branches.includes(b.id) ? "border-indigo-600 bg-indigo-50 text-indigo-700" : "border-slate-300 text-slate-600"}`}>
              <input type="checkbox" className="sr-only" checked={form.allowed_branches.includes(b.id)} onChange={() => toggleBranch(b.id)} />{b.name}
            </label>
          ))}
        </div>
      </fieldset>
      <Field label="Description"><textarea rows={3} maxLength={2000} className={inputCls} value={form.description} onChange={set("description")} /></Field>
    </ModalForm>
  );
}

const NEXT = { APPLIED: ["SHORTLISTED", "REJECTED"], SHORTLISTED: ["INTERVIEW", "REJECTED"], INTERVIEW: ["SELECTED", "REJECTED"], SELECTED: [], REJECTED: [] };

function ApplicantsModal({ drive, onClose, onChanged }) {
  const [filter, setFilter] = useState("");
  const list = useAsync(() => (drive ? placementService.applicants(drive.id, filter) : Promise.resolve([])), [drive?.id, filter]);
  const [sel, setSel] = useState(new Set());
  const [status, setStatus] = useState("SHORTLISTED");
  const [remarks, setRemarks] = useState("");
  const [msg, setMsg] = useState({ ok: "", err: "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => { setSel(new Set()); setMsg({ ok: "", err: "" }); }, [drive?.id, filter]);
  if (!drive) return null;

  const rows = list.data || [];
  const toggle = (id) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const allSelected = rows.length > 0 && rows.every((r) => sel.has(r.id));
  const apply = async () => {
    setBusy(true); setMsg({ ok: "", err: "" });
    try {
      const r = await placementService.bulkStatus({ applications: [...sel], status, remarks, drive: drive.id });
      setMsg({ ok: `${r.updated} application(s) moved to ${status}.`, err: "" }); setSel(new Set()); list.reload(); onChanged();
    } catch (e) {
      const d = e?.response?.data?.applications;
      setMsg({ ok: "", err: Array.isArray(d) ? d.map((x) => `#${x.application}: ${x.error}`).join(" · ") : errMsg(e) });
    } finally { setBusy(false); }
  };

  return (
    <ModalForm open wide title={`Applicants · ${drive.company_name} — ${drive.title}`} onClose={onClose} onSubmit={apply} submitting={busy} submitLabel={`Update ${sel.size} selected`}>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Filter"><select className={inputCls} value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">All statuses</option>{Object.keys(NEXT).map((s) => <option key={s}>{s}</option>)}</select></Field>
        <Field label="Move selected to"><select className={inputCls} value={status} onChange={(e) => setStatus(e.target.value)}>{Object.keys(NEXT).filter((s) => s !== "APPLIED").map((s) => <option key={s}>{s}</option>)}</select></Field>
        <div className="min-w-48 flex-1"><Field label="Remarks (optional)"><input maxLength={300} className={inputCls} value={remarks} onChange={(e) => setRemarks(e.target.value)} /></Field></div>
      </div>
      {msg.ok && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">{msg.ok}</p>}
      {msg.err && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{msg.err}</p>}
      {list.loading ? <LoadingState /> : list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : !rows.length ? <EmptyState title="No applicants" description="Faculty only see applicants from their assigned students." /> : (
        <div className="max-h-96 overflow-auto rounded-lg border border-slate-200">
          <table className="min-w-full text-left text-sm">
            <thead className="sticky top-0 bg-slate-50 text-xs uppercase text-slate-500"><tr>
              <th className="px-3 py-2"><input type="checkbox" aria-label="Select all" checked={allSelected} onChange={() => setSel(allSelected ? new Set() : new Set(rows.map((r) => r.id)))} /></th>
              <th className="px-3 py-2">Student</th><th className="px-3 py-2">Branch</th><th className="px-3 py-2">CGPA</th><th className="px-3 py-2">Backlogs</th><th className="px-3 py-2">Status</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.id} className={sel.has(r.id) ? "bg-indigo-50" : ""}>
                  <td className="px-3 py-2"><input type="checkbox" aria-label={`Select ${r.enrollment_no}`} checked={sel.has(r.id)} onChange={() => toggle(r.id)} /></td>
                  <td className="px-3 py-2"><b>{r.enrollment_no}</b> · {r.name}</td><td className="px-3 py-2">{r.branch}</td>
                  <td className="px-3 py-2">{fmt(r.cgpa)}</td><td className="px-3 py-2">{r.active_backlogs}</td><td className="px-3 py-2"><Badge status={r.status} /></td>
                </tr>))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-xs text-slate-500">Allowed moves: Applied → Shortlisted/Rejected, Shortlisted → Interview/Rejected, Interview → Selected/Rejected. The whole batch is rejected if any row is invalid.</p>
    </ModalForm>
  );
}

function VerificationQueue() {
  const q = useAsync(growthService.verifications, []);
  const [err, setErr] = useState("");
  const act = async (item, decision) => {
    setErr("");
    try { await growthService.verify(item.type, item.id, decision); q.reload(); } catch (e) { setErr(errMsg(e)); }
  };
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold text-slate-900">Pending verifications</h2>
      {err && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{err}</p>}
      {q.loading ? <LoadingState /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : (
        <DataTable rows={q.data.map((x) => ({ ...x, key: `${x.type}-${x.id}` }))} rowKey="key" searchKeys={["enrollment_no", "student_name", "title", "organisation"]} pageSize={5}
          emptyTitle="Nothing to verify" emptyDescription="Student certifications and internships awaiting review appear here."
          columns={[
            { key: "type", header: "Type", filter: true }, { key: "enrollment_no", header: "Student" }, { key: "title", header: "Title" }, { key: "organisation", header: "Issuer / company" },
            { key: "url", header: "Evidence", render: (r) => r.url ? <a href={r.url} target="_blank" rel="noreferrer noopener" className="text-indigo-600 underline">Open</a> : "—" },
            { key: "act", header: "", render: (r) => (<span className="flex gap-2">
              <button onClick={() => act(r, "VERIFY")} className="rounded bg-emerald-600 px-2 py-1 text-xs text-white">Verify</button>
              <button onClick={() => act(r, "REJECT")} className="rounded bg-rose-600 px-2 py-1 text-xs text-white">Reject</button></span>) },
          ]} />
      )}
    </section>
  );
}

export default function PlacementManagement() {
  const drives = useAsync(() => placementService.drives(), []);
  const [edit, setEdit] = useState(null);
  const [view, setView] = useState(null);
  return (
    <>
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold text-slate-900">Placement management</h1>
        <button onClick={() => setEdit({})} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700">+ Create drive</button>
      </div>
      {drives.loading ? <LoadingState /> : drives.error ? <ErrorState error={drives.error} onRetry={drives.reload} /> : (
        <DataTable rows={drives.data} searchKeys={["company_name", "title"]} emptyTitle="No drives yet" emptyDescription="Create the first placement drive."
          columns={[
            { key: "company_name", header: "Company" }, { key: "title", header: "Role" },
            { key: "package_lpa", header: "LPA", render: (r) => Number(r.package_lpa).toFixed(2) },
            { key: "min_cgpa", header: "Min CGPA", render: (r) => Number(r.min_cgpa).toFixed(2) }, { key: "max_backlogs", header: "Max backlogs" },
            { key: "status", header: "Status", filter: true, render: (r) => <Badge status={r.status} /> },
            { key: "deadline", header: "Deadline", render: (r) => new Date(r.deadline).toLocaleDateString() }, { key: "applicants_count", header: "Applicants" },
            { key: "act", header: "", render: (r) => (<span className="flex gap-2">
              <button onClick={() => setView(r)} className="rounded bg-indigo-600 px-2 py-1 text-xs text-white">Applicants</button>
              <button onClick={() => setEdit(r)} className="rounded border border-slate-300 px-2 py-1 text-xs">Edit</button></span>) },
          ]} />
      )}
      <VerificationQueue />
      <DriveModal drive={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); drives.reload(); }} />
      <ApplicantsModal drive={view} onClose={() => setView(null)} onChanged={drives.reload} />
    </>
  );
}
