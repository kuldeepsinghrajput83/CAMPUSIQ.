export default function LoadingState({ label = "Loading…", fullscreen = false }) {
  return (
    <div className={`flex items-center justify-center gap-3 text-slate-500 ${fullscreen ? "min-h-screen" : "py-10"}`} role="status">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" />
      <span className="text-sm">{label}</span>
    </div>
  );
}
