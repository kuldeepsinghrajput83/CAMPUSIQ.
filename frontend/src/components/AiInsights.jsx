import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useAsync from "../hooks/useAsync";
import { aiService } from "../services/aiService";
import { errMsg, fmt } from "../utils/errors";
import StatCard from "./ui/StatCard";
import Badge from "./ui/Badge";
import DataTable from "./ui/DataTable";
import LoadingState from "./ui/LoadingState";
import ErrorState from "./ui/ErrorState";
import EmptyState from "./ui/EmptyState";

const RISK_TONE = { LOW: "green", MEDIUM: "amber", HIGH: "red" };
const RISK_TEXT = { LOW: "On track", MEDIUM: "Needs attention", HIGH: "At risk — act now" };

const Card = ({ title, children, footer }) => (
  <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
    <h3 className="font-semibold text-slate-900">{title}</h3>
    <div className="flex-1 space-y-3">{children}</div>
    {footer && <p className="text-xs text-slate-400">{footer}</p>}
  </div>
);
const Heading = ({ children }) => <h2 className="text-lg font-semibold text-slate-900">{children} <span className="ml-1 rounded bg-violet-100 px-1.5 py-0.5 align-middle text-xs font-semibold text-violet-700">AI</span></h2>;

function RiskCard() {
  const r = useAsync(aiService.riskMe, []);
  return (
    <Card title="Academic risk" footer="Combines attendance, internal marks, SGPA trend and backlogs using transparent rules plus a model trained on past results.">
      {r.loading ? <LoadingState /> : r.error ? <ErrorState error={r.error} onRetry={r.reload} /> : (
        <>
          <div className="flex items-center gap-3"><Badge tone={RISK_TONE[r.data.level]}>{r.data.level}</Badge><span className="text-sm text-slate-600">{RISK_TEXT[r.data.level]}</span></div>
          {r.data.factors.length ? (
            <ul className="space-y-1.5">{r.data.factors.map((f) => (
              <li key={f.feature} className="rounded-lg bg-slate-50 px-3 py-1.5 text-sm text-slate-700">• {f.message}</li>))}
            </ul>
          ) : <p className="text-sm text-emerald-700">No risk factors detected. Keep it up!</p>}
        </>
      )}
    </Card>
  );
}

function ReadinessCard() {
  const r = useAsync(aiService.readinessMe, []);
  const d = r.data;
  const tone = d && (d.readiness_pct >= 75 ? "bg-emerald-500" : d.readiness_pct >= 50 ? "bg-amber-500" : "bg-rose-500");
  return (
    <Card title="Placement readiness" footer={d?.ml_pct !== null && d?.ml_pct !== undefined ? "Blend of a transparent score and a model trained on past placement outcomes." : "Transparent weighted score (a model is blended in once enough placement history exists)."}>
      {r.loading ? <LoadingState /> : r.error ? <ErrorState error={r.error} onRetry={r.reload} /> : (
        <>
          <div>
            <div className="flex items-end justify-between"><span className="text-3xl font-bold text-slate-900">{Math.round(d.readiness_pct)}%</span><Badge tone={d.readiness_pct >= 75 ? "green" : d.readiness_pct >= 50 ? "amber" : "red"}>{d.label}</Badge></div>
            <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-slate-100"><div className={`h-full rounded-full ${tone}`} style={{ width: `${d.readiness_pct}%` }} /></div>
          </div>
          {d.gaps.length > 0 && (
            <div><p className="mb-1 text-sm font-medium text-slate-700">Biggest gaps</p>
              <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-600">{d.gaps.slice(0, 3).map((g) => <li key={g.area}>{g.recommendation}</li>)}</ol></div>
          )}
          {d.drive_gaps.length > 0 && (
            <div className="rounded-lg bg-indigo-50 p-2 text-xs text-indigo-900"><p className="font-medium">Closest open drives</p>
              {d.drive_gaps.slice(0, 2).map((g) => <p key={g.drive_id}>{g.company} · {g.title}: {g.needs.join(" ")}</p>)}</div>
          )}
        </>
      )}
    </Card>
  );
}

function AdvisorCard() {
  const [state, setState] = useState({ loading: false, data: null, error: "" });
  const run = async (regen) => {
    setState((s) => ({ ...s, loading: true, error: "" }));
    try { setState({ loading: false, data: await (regen ? aiService.regenerateAdvisor() : aiService.advisor()), error: "" }); }
    catch (e) { setState((s) => ({ ...s, loading: false, error: errMsg(e) })); }
  };
  const { data } = state;
  return (
    <Card title="Study & career advisor" footer="Plans use only your academic facts — your name and ID are never sent to the AI service.">
      {!data && !state.loading && <button onClick={() => run(false)} className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white hover:bg-violet-700">Get my improvement plan</button>}
      {state.loading && <LoadingState label="Building your plan…" />}
      {state.error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{state.error}</p>}
      {data && (
        <div className="space-y-3 text-sm">
          <div className="flex items-center justify-between">
            <Badge tone={data.source === "LLM" ? "indigo" : "slate"}>{data.source === "LLM" ? "AI-generated" : "Rule-based plan"}</Badge>
            <button onClick={() => run(true)} disabled={state.loading} className="text-xs text-violet-700 hover:underline">Regenerate</button>
          </div>
          {data.source === "FALLBACK" && <p className="text-xs text-slate-500">{data.fallback_reason === "no_api_key" ? "AI service is not configured, so this plan is built from your records by fixed rules." : "The AI service was unavailable, so a rule-based plan is shown."}</p>}
          <p className="text-slate-700">{data.plan.summary}</p>
          {data.plan.priorities.map((p, i) => (
            <div key={i} className="rounded-lg border border-slate-200 p-2.5">
              <p className="font-medium text-slate-800">{p.area}{p.timeframe ? <span className="ml-2 text-xs font-normal text-slate-400">{p.timeframe}</span> : null}</p>
              <p className="text-slate-700">{p.action}</p>{p.why && <p className="text-xs text-slate-500">Why: {p.why}</p>}
            </div>))}
          {data.plan.subject_focus?.length > 0 && <div><p className="font-medium text-slate-800">Subject focus</p><ul className="list-disc pl-5 text-slate-600">{data.plan.subject_focus.map((s, i) => <li key={i}><b>{s.subject}</b>: {s.action}</li>)}</ul></div>}
          {data.plan.weekly_plan?.length > 0 && (
            <details className="rounded-lg bg-slate-50 p-2"><summary className="cursor-pointer font-medium text-slate-800">4-week plan</summary>
              {data.plan.weekly_plan.map((w) => <div key={w.week} className="mt-2"><p className="font-medium">Week {w.week}: {w.focus}</p><ul className="list-disc pl-5 text-slate-600">{w.tasks.map((t, i) => <li key={i}>{t}</li>)}</ul></div>)}
            </details>)}
          {data.plan.career?.length > 0 && <div><p className="font-medium text-slate-800">Career</p><ul className="list-disc pl-5 text-slate-600">{data.plan.career.map((c, i) => <li key={i}>{c}</li>)}</ul></div>}
        </div>
      )}
    </Card>
  );
}

export function StudentAiInsights() {
  return (
    <section id="ai" className="scroll-mt-20 space-y-3">
      <Heading>AI insights & risk</Heading>
      <div className="grid gap-4 xl:grid-cols-3"><RiskCard /><ReadinessCard /><AdvisorCard /></div>
    </section>
  );
}

export function FacultyAiInsights() {
  const sum = useAsync(aiService.riskSummary, []);
  const list = useAsync(() => aiService.riskStudents({ page_size: 50 }), []);
  const rows = (list.data?.results || []).filter((r) => r.level !== "LOW").map((r) => ({ ...r, factor_text: r.factors.map((f) => f.message).join("; ") }));
  return (
    <section id="ai" className="scroll-mt-20 space-y-3">
      <Heading>AI risk insights</Heading>
      {sum.loading ? <LoadingState /> : sum.error ? <ErrorState error={sum.error} onRetry={sum.reload} /> : (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard label="High risk" value={sum.data.counts.HIGH} tone="rose" />
            <StatCard label="Medium risk" value={sum.data.counts.MEDIUM} tone="amber" />
            <StatCard label="Low risk" value={sum.data.counts.LOW} tone="emerald" />
            <StatCard label="Most common factor" value={sum.data.top_factors[0]?.factor ?? "—"} hint={sum.data.top_factors[0] ? `${sum.data.top_factors[0].students} student(s)` : ""} tone="slate" />
          </div>
          <p className="text-xs text-slate-500">{sum.data.model.ml_active ? `Hybrid rules + ML model v${sum.data.model.version}.` : "Rule-based scoring (an ML model is added once an admin trains it on enough history)."} High-risk students trigger a notification automatically.</p>
        </>
      )}
      {list.loading ? null : list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : (
        <DataTable rows={rows} rowKey="student_id" searchKeys={["enrollment_no", "name"]} pageSize={6} emptyTitle="No at-risk students" emptyDescription="Everyone assigned to you is currently low risk."
          columns={[
            { key: "enrollment_no", header: "Student" }, { key: "name", header: "Name" }, { key: "level", header: "Risk", filter: true, render: (r) => <Badge tone={RISK_TONE[r.level]}>{r.level}</Badge> },
            { key: "probability", header: "Score", render: (r) => `${Math.round(r.probability * 100)}%` },
            { key: "factor_text", header: "Top factors", render: (r) => <span className="block max-w-md whitespace-normal text-xs">{r.factor_text}</span> },
          ]} />
      )}
    </section>
  );
}

export function AdminAiInsights() {
  const sum = useAsync(aiService.riskSummary, []);
  const models = useAsync(aiService.models, []);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState({ ok: "", err: "" });
  const act = async (key, fn, text) => {
    setBusy(key); setMsg({ ok: "", err: "" });
    try { const r = await fn(); setMsg({ ok: text(r), err: "" }); sum.reload(); models.reload(); } catch (e) { setMsg({ ok: "", err: errMsg(e) }); } finally { setBusy(""); }
  };
  return (
    <section id="ai" className="scroll-mt-20 space-y-3">
      <Heading>AI insights & risk</Heading>
      <div className="flex flex-wrap gap-2">
        <button disabled={!!busy} onClick={() => act("scan", aiService.scan, (r) => `Scanned ${r.students} students: ${r.counts.HIGH} high risk, ${r.new_high_alerts} new alert(s) sent.`)} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60">{busy === "scan" ? "Scanning…" : "Scan all students now"}</button>
        <button disabled={!!busy} onClick={() => act("risk", () => aiService.train("RISK"), (r) => `Risk model v${r.version} trained on ${r.samples} samples (AUC ${r.metrics.roc_auc ?? "n/a"}).`)} className="rounded-lg border border-indigo-600 px-4 py-2 text-sm font-medium text-indigo-700 disabled:opacity-60">{busy === "risk" ? "Training…" : "Train risk model"}</button>
        <button disabled={!!busy} onClick={() => act("ready", () => aiService.train("READINESS"), (r) => `Readiness model v${r.version} trained on ${r.samples} samples.`)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 disabled:opacity-60">{busy === "ready" ? "Training…" : "Train readiness model"}</button>
      </div>
      {msg.ok && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">{msg.ok}</p>}
      {msg.err && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{msg.err}</p>}
      {sum.loading ? <LoadingState /> : sum.error ? <ErrorState error={sum.error} onRetry={sum.reload} /> : (
        <div className="grid gap-4 xl:grid-cols-2">
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-3">
              <StatCard label="High" value={sum.data.counts.HIGH} tone="rose" /><StatCard label="Medium" value={sum.data.counts.MEDIUM} tone="amber" /><StatCard label="Low" value={sum.data.counts.LOW} tone="emerald" />
            </div>
            {models.data && (
              <div className="rounded-xl border border-slate-200 bg-white p-3 text-sm shadow-sm">
                <p>AI advisor: {models.data.llm.configured ? <Badge tone="green">LLM on ({models.data.llm.provider})</Badge> : <Badge tone="slate">Rule-based fallback (no API key)</Badge>}</p>
                {models.data.models.filter((m) => m.active).map((m) => <p key={m.name} className="mt-1 text-xs text-slate-600">{m.name} v{m.version} · {m.algorithm} · {m.samples} samples{m.metrics?.roc_auc ? ` · AUC ${fmt(m.metrics.roc_auc, 2)}` : ""}</p>)}
                {!models.data.models.some((m) => m.active) && <p className="mt-1 text-xs text-slate-500">No trained model yet — rule-based scoring is in use.</p>}
              </div>)}
          </div>
          {sum.data.by_branch.length ? (
            <div className="h-64 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
              <ResponsiveContainer width="100%" height="100%"><BarChart data={sum.data.by_branch} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="branch" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} /><Tooltip /><Legend />
                <Bar dataKey="HIGH" stackId="a" fill="#ef4444" /><Bar dataKey="MEDIUM" stackId="a" fill="#f59e0b" /><Bar dataKey="LOW" stackId="a" fill="#10b981" />
              </BarChart></ResponsiveContainer>
            </div>) : <EmptyState title="No risk data yet" description="Run a scan to score all students." />}
        </div>
      )}
    </section>
  );
}
