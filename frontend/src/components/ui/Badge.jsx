const TONES = {
  green: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200/80",
  red: "bg-rose-50 text-rose-700 ring-1 ring-rose-200/80",
  amber: "bg-amber-50 text-amber-700 ring-1 ring-amber-200/80",
  blue: "bg-sky-50 text-sky-700 ring-1 ring-sky-200/80",
  slate: "bg-slate-100 text-slate-700 ring-1 ring-slate-200/80",
  indigo: "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200/80",
};
const STATUS_TONE = {
  VERIFIED: "green",
  PENDING: "amber",
  REJECTED: "red",
  SELECTED: "green",
  SHORTLISTED: "blue",
  INTERVIEW: "indigo",
  APPLIED: "slate",
  OPEN: "green",
  DRAFT: "slate",
  CLOSED: "red",
};

export default function Badge({ tone, status, children }) {
  const t = tone || STATUS_TONE[status] || "slate";
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONES[t]}`}>
      {children ?? status}
    </span>
  );
}
