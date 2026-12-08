const TONES = {
  indigo: { dot: "bg-indigo-500", bg: "bg-indigo-50 text-indigo-700", bar: "from-indigo-500 to-violet-500" },
  emerald: { dot: "bg-emerald-500", bg: "bg-emerald-50 text-emerald-700", bar: "from-emerald-500 to-teal-500" },
  amber: { dot: "bg-amber-500", bg: "bg-amber-50 text-amber-700", bar: "from-amber-500 to-orange-500" },
  rose: { dot: "bg-rose-500", bg: "bg-rose-50 text-rose-700", bar: "from-rose-500 to-pink-500" },
  sky: { dot: "bg-sky-500", bg: "bg-sky-50 text-sky-700", bar: "from-sky-500 to-indigo-500" },
  slate: { dot: "bg-slate-500", bg: "bg-slate-100 text-slate-700", bar: "from-slate-400 to-slate-600" },
};

export default function StatCard({ label, value, hint, tone = "indigo" }) {
  const t = TONES[tone] || TONES.indigo;
  return (
    <div className="group relative overflow-hidden rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-slate-300/80 hover:shadow-md">
      <div className={`absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${t.bar} opacity-85`} />
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</p>
        <span className={`inline-flex h-6 w-6 items-center justify-center rounded-lg ${t.bg}`}>
          <span className={`h-2 w-2 rounded-full ${t.dot}`} />
        </span>
      </div>
      <p className="mt-2.5 text-2xl font-extrabold tracking-tight text-slate-900">{value ?? "—"}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}
