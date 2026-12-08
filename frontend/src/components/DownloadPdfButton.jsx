import { useState } from "react";
import { downloadPdf } from "../services/reportService";

export default function DownloadPdfButton({ kind, variant = "default", children }) {
  const [state, setState] = useState({ busy: false, error: "" });
  const run = async () => {
    setState({ busy: true, error: "" });
    try {
      await downloadPdf(kind);
      setState({ busy: false, error: "" });
    } catch (e) {
      const status = e?.response?.status;
      setState({
        busy: false,
        error: status === 400 ? "No grading rule or results configured yet." : "Could not generate the PDF.",
      });
    }
  };
  const cls =
    variant === "light"
      ? "inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/10 px-3.5 py-2 text-xs font-semibold text-white backdrop-blur transition hover:bg-white/20 disabled:opacity-60"
      : "inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3.5 py-2 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-100 disabled:opacity-60";

  return (
    <span className="inline-flex flex-col items-start gap-1">
      <button onClick={run} disabled={state.busy} className={cls}>
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4" />
          <polyline points="7 10 12 15 17 10" />
          <line x1="12" y1="15" x2="12" y2="3" />
        </svg>
        {state.busy ? "Preparing…" : children}
      </button>
      {state.error && (
        <span className={`text-xs ${variant === "light" ? "text-rose-200" : "text-rose-600"}`} role="alert">
          {state.error}
        </span>
      )}
    </span>
  );
}
