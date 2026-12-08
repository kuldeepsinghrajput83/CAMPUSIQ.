import { useState } from "react";
import useAsync from "../../hooks/useAsync";
import { growthService } from "../../services/growthService";
import { errMsg } from "../../utils/errors";
import DownloadPdfButton from "../../components/DownloadPdfButton";
import LoadingState from "../../components/ui/LoadingState";
import ErrorState from "../../components/ui/ErrorState";
import EmptyState from "../../components/ui/EmptyState";
import CrudSection from "../../components/CrudSection";
import { inputCls } from "../../components/ui/ModalForm";

const LEVELS = [[1, "Beginner"], [2, "Intermediate"], [3, "Advanced"], [4, "Expert"]];
const BAND_COLOR = { Excellent: "#059669", Strong: "#4f46e5", Developing: "#d97706", "Getting started": "#64748b" };

function GrowthScoreCard({ score }) {
  const color = BAND_COLOR[score.band] || "#4f46e5";
  const r = 54, c = 2 * Math.PI * r;
  return (
    <div className="grid gap-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-[auto_1fr]">
      <div className="flex flex-col items-center justify-center">
        <svg width="140" height="140" viewBox="0 0 140 140" role="img" aria-label={`Growth score ${score.score} out of 100`}>
          <circle cx="70" cy="70" r={r} fill="none" stroke="#e2e8f0" strokeWidth="12" />
          <circle cx="70" cy="70" r={r} fill="none" stroke={color} strokeWidth="12" strokeLinecap="round"
            strokeDasharray={`${(score.score / 100) * c} ${c}`} transform="rotate(-90 70 70)" />
          <text x="70" y="68" textAnchor="middle" className="fill-slate-900 text-3xl font-bold" fontSize="30" fontWeight="700">{Math.round(score.score)}</text>
          <text x="70" y="88" textAnchor="middle" fontSize="11" fill="#64748b">out of 100</text>
        </svg>
        <p className="mt-1 font-semibold" style={{ color }}>{score.band}</p>
      </div>
      <div className="space-y-3">
        <h2 className="text-lg font-semibold text-slate-900">Growth score</h2>
        {score.components.map((c2) => (
          <div key={c2.key}>
            <div className="flex justify-between text-xs text-slate-600">
              <span>{c2.label} <span className="text-slate-400">· weight {c2.weight}</span></span>
              <span>{c2.score}/100 → <b>+{c2.contribution}</b></span>
            </div>
            <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full" style={{ width: `${c2.score}%`, background: color }} /></div>
          </div>
        ))}
        {score.next_steps.length > 0 && (
          <div className="rounded-lg bg-indigo-50 p-3 text-sm text-indigo-900">
            <p className="font-medium">Next best steps</p>
            <ul className="mt-1 list-disc pl-5">{score.next_steps.map((s) => <li key={s}>{s}</li>)}</ul>
          </div>
        )}
        <p className="text-xs text-slate-500">Verified internships and certifications count fully; pending ones count half until faculty verifies them.</p>
      </div>
    </div>
  );
}

function SkillsSection({ onChange }) {
  const skills = useAsync(growthService.mySkills.list, []);
  const catalog = useAsync(growthService.skillCatalog, []);
  const [skill, setSkill] = useState("");
  const [level, setLevel] = useState(2);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const mine = new Set((skills.data || []).map((s) => s.skill));
  const available = (catalog.data || []).filter((s) => !mine.has(s.id));
  const run = async (fn) => { setError(""); setBusy(true); try { await fn(); skills.reload(); onChange(); } catch (e) { setError(errMsg(e)); } finally { setBusy(false); } };

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold text-slate-900">Skills</h2>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await growthService.mySkills.create({ skill: Number(skill), level: Number(level) }); setSkill(""); }); }}>
        <label className="text-sm"><span className="mb-1 block font-medium text-slate-700">Skill</span>
          <select required value={skill} onChange={(e) => setSkill(e.target.value)} className={inputCls} aria-label="Skill">
            <option value="">Select from catalog…</option>{available.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select></label>
        <label className="text-sm"><span className="mb-1 block font-medium text-slate-700">Level</span>
          <select value={level} onChange={(e) => setLevel(e.target.value)} className={inputCls} aria-label="Level">{LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <button disabled={busy || !skill} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">Add skill</button>
      </form>
      {!catalog.loading && !catalog.data?.length && <p className="text-xs text-amber-700">The skill catalog is empty — ask faculty or admin to add skills.</p>}
      {error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{error}</p>}
      {skills.loading ? <LoadingState /> : skills.error ? <ErrorState error={skills.error} onRetry={skills.reload} /> : !skills.data.length ? (
        <EmptyState title="No skills yet" description="Pick a skill and your proficiency level above." />
      ) : (
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {skills.data.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
              <div><p className="font-medium text-slate-800">{s.skill_name}</p><p className="text-xs text-slate-500">{s.category}</p></div>
              <div className="flex items-center gap-2">
                <select value={s.level} aria-label={`Level for ${s.skill_name}`} disabled={busy} onChange={(e) => run(() => growthService.mySkills.update(s.id, { level: Number(e.target.value) }))} className="rounded border border-slate-300 px-1 py-1 text-xs">
                  {LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <button aria-label={`Remove ${s.skill_name}`} disabled={busy} onClick={() => run(() => growthService.mySkills.remove(s.id))} className="text-rose-600 hover:text-rose-800">✕</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const PROJECT_FIELDS = [
  { name: "title", label: "Title", required: true, show: true }, { name: "tech_stack", label: "Tech stack", show: true, placeholder: "React, Django" },
  { name: "repo_url", label: "Repository URL", type: "url", show: true, truncate: true }, { name: "started_on", label: "Started", type: "date" },
  { name: "completed_on", label: "Completed", type: "date", show: true }, { name: "description", label: "Description", type: "textarea" },
];
const CERT_FIELDS = [
  { name: "title", label: "Certification", required: true, show: true }, { name: "issuer", label: "Issuer", required: true, show: true },
  { name: "issued_on", label: "Issued on", type: "date", required: true, show: true }, { name: "expires_on", label: "Expires on", type: "date" },
  { name: "credential_id", label: "Credential ID" }, { name: "credential_url", label: "Credential URL", type: "url" },
  { name: "verification_status", label: "Status", show: true, badge: true, readOnly: true },
];
const INTERN_FIELDS = [
  { name: "company_name", label: "Company", required: true, show: true }, { name: "role", label: "Role", required: true, show: true },
  { name: "start_date", label: "Start date", type: "date", required: true, show: true }, { name: "end_date", label: "End date (blank = ongoing)", type: "date", show: true },
  { name: "certificate_url", label: "Certificate URL", type: "url" }, { name: "description", label: "Description", type: "textarea" },
  { name: "verification_status", label: "Status", show: true, badge: true, readOnly: true },
];
const Crud = CrudSection;

export default function GrowthProfile() {
  const profile = useAsync(growthService.profile, []);
  if (profile.loading) return <LoadingState label="Loading your growth profile…" />;
  if (profile.error) return <ErrorState error={profile.error} onRetry={profile.reload} />;
  const reloadScore = () => profile.reload();
  return (
    <>
      <div className="flex justify-end"><DownloadPdfButton kind="resume">Download résumé summary (PDF)</DownloadPdfButton></div>
      <GrowthScoreCard score={profile.data.score} />
      <SkillsSection onChange={reloadScore} />
      <Crud title="Projects" service={growthService.projects} fields={PROJECT_FIELDS} itemLabel="project" onChange={reloadScore} />
      <Crud title="Certifications" hint="Faculty verify these; verified entries count fully toward your score." service={growthService.certifications} fields={CERT_FIELDS} itemLabel="certification" onChange={reloadScore} />
      <Crud title="Internships" hint="Add the certificate link so faculty can verify it." service={growthService.internships} fields={INTERN_FIELDS} itemLabel="internship" onChange={reloadScore} />
    </>
  );
}
