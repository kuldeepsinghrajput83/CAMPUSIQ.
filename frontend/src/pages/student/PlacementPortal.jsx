import { useState } from "react";
import useAsync from "../../hooks/useAsync";
import { placementService } from "../../services/placementService";
import { errMsg } from "../../utils/errors";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";
import Badge from "../../components/ui/Badge";

const STEPS = ["APPLIED", "SHORTLISTED", "INTERVIEW", "SELECTED"];

function Tracker({ status }) {
  const rejected = status === "REJECTED";
  const idx = STEPS.indexOf(status);
  return (
    <ol className="flex items-center gap-1 text-xs" aria-label={`Application status: ${status}`}>
      {STEPS.map((s, i) => {
        const done = !rejected && i <= idx;
        return (
          <li key={s} className="flex items-center gap-1">
            <span className={`flex h-6 w-6 items-center justify-center rounded-full font-bold ${done ? "bg-emerald-600 text-white" : "bg-slate-200 text-slate-500"}`}>{done ? "✓" : i + 1}</span>
            <span className={done ? "font-medium text-slate-800" : "text-slate-400"}>{s[0] + s.slice(1).toLowerCase()}</span>
            {i < STEPS.length - 1 && <span className="mx-1 h-px w-4 bg-slate-300" />}
          </li>
        );
      })}
      {rejected && <li className="ml-2"><Badge tone="red">Not selected</Badge></li>}
    </ol>
  );
}

function DriveCard({ drive, onApply, busy }) {
  const [showAll, setShowAll] = useState(false);
  const e = drive.eligibility;
  const failed = e.reasons.filter((r) => !r.passed);
  const deadline = new Date(drive.deadline);
  return (
    <article className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold text-slate-900">{drive.title}</h3>
          <p className="text-sm text-slate-600">{drive.company_name} · <b>{Number(drive.package_lpa).toFixed(2)} LPA</b></p>
        </div>
        {e.eligible ? <Badge tone="green">✓ Eligible</Badge> : <Badge tone="red">✕ Not eligible</Badge>}
      </div>
      <dl className="grid grid-cols-2 gap-2 text-xs text-slate-600 sm:grid-cols-4">
        <div><dt className="text-slate-400">Min CGPA</dt><dd className="font-medium">{Number(drive.min_cgpa).toFixed(2)}</dd></div>
        <div><dt className="text-slate-400">Max backlogs</dt><dd className="font-medium">{drive.max_backlogs}</dd></div>
        <div><dt className="text-slate-400">Branches</dt><dd className="font-medium">{drive.allowed_branch_names.length ? drive.allowed_branch_names.join(", ") : "All"}</dd></div>
        <div><dt className="text-slate-400">Deadline</dt><dd className="font-medium">{deadline.toLocaleString()}</dd></div>
      </dl>
      {drive.description && <p className="text-sm text-slate-600">{drive.description}</p>}
      {failed.length > 0 && (
        <ul className="space-y-1">{failed.map((r) => <li key={r.code} className="rounded-lg bg-rose-50 px-3 py-1.5 text-xs text-rose-800">✕ {r.message}</li>)}</ul>
      )}
      <button onClick={() => setShowAll((v) => !v)} className="text-xs text-indigo-600 hover:underline">{showAll ? "Hide" : "Show"} all eligibility checks</button>
      {showAll && <ul className="space-y-1 text-xs">{e.reasons.map((r) => <li key={r.code} className={r.passed ? "text-emerald-700" : "text-rose-700"}>{r.passed ? "✓" : "✕"} {r.message}</li>)}</ul>}
      <div className="flex items-center justify-between">
        {drive.application_status ? <div className="flex items-center gap-2 text-sm">Your application: <Badge status={drive.application_status} /></div> : <span />}
        <button disabled={!e.eligible || !!drive.application_status || busy} onClick={() => onApply(drive)}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50">
          {drive.application_status ? "Applied" : "Apply now"}
        </button>
      </div>
    </article>
  );
}

export default function PlacementPortal() {
  const [tab, setTab] = useState("drives");
  const [onlyEligible, setOnlyEligible] = useState(false);
  const drives = useAsync(() => placementService.drives(), []);
  const apps = useAsync(placementService.myApplications, []);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({ ok: "", err: "" });

  const apply = async (d) => {
    setBusy(true); setMsg({ ok: "", err: "" });
    try {
      await placementService.apply(d.id);
      setMsg({ ok: `Applied to ${d.company_name} — ${d.title}.`, err: "" });
      drives.reload(); apps.reload();
    } catch (e) { setMsg({ ok: "", err: errMsg(e) }); drives.reload(); } finally { setBusy(false); }
  };

  const rows = (drives.data || []).filter((d) => !onlyEligible || d.eligibility.eligible);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold text-slate-900">Placement portal</h1>
        <div className="inline-flex rounded-xl bg-slate-100 p-1" role="tablist">
          {[["drives", "Open drives"], ["applications", `My applications${apps.data ? ` (${apps.data.length})` : ""}`]].map(([k, l]) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`rounded-lg px-4 py-1.5 text-sm font-medium ${tab === k ? "bg-white text-indigo-700 shadow" : "text-slate-600"}`}>{l}</button>
          ))}
        </div>
      </div>
      {msg.ok && <p className="rounded-lg bg-emerald-50 px-4 py-2 text-sm text-emerald-800" role="status">{msg.ok}</p>}
      {msg.err && <p className="rounded-lg bg-rose-50 px-4 py-2 text-sm text-rose-700" role="alert">{msg.err}</p>}

      {tab === "drives" && (
        <section className="space-y-3">
          <label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" checked={onlyEligible} onChange={(e) => setOnlyEligible(e.target.checked)} />Show only drives I'm eligible for</label>
          {drives.loading ? <LoadingState /> : drives.error ? <ErrorState error={drives.error} onRetry={drives.reload} /> : !rows.length ? (
            <EmptyState title={onlyEligible ? "No eligible drives right now" : "No open drives"} description={onlyEligible ? "Untick the filter to see why you don't qualify." : "New drives appear here when the placement cell opens them."} />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">{rows.map((d) => <DriveCard key={d.id} drive={d} onApply={apply} busy={busy} />)}</div>
          )}
        </section>
      )}

      {tab === "applications" && (
        <section className="space-y-3">
          {apps.loading ? <LoadingState /> : apps.error ? <ErrorState error={apps.error} onRetry={apps.reload} /> : !apps.data.length ? (
            <EmptyState title="No applications yet" description="Apply to an eligible drive and track it here." />
          ) : apps.data.map((a) => (
            <div key={a.id} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div><p className="font-semibold text-slate-900">{a.drive_title}</p><p className="text-sm text-slate-600">{a.company_name} · {Number(a.package_lpa).toFixed(2)} LPA</p></div>
                <Badge status={a.status} />
              </div>
              <Tracker status={a.status} />
              <p className="text-xs text-slate-500">Applied {new Date(a.applied_at).toLocaleDateString()} · Updated {new Date(a.updated_at).toLocaleDateString()}{a.remarks ? ` · Note: ${a.remarks}` : ""}</p>
            </div>
          ))}
        </section>
      )}
    </>
  );
}
