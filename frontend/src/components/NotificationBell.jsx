import { useCallback, useEffect, useRef, useState } from "react";
import { notificationService } from "../services/notificationService";

const LEVEL = { INFO: "bg-sky-500", SUCCESS: "bg-emerald-500", WARNING: "bg-amber-500", ALERT: "bg-rose-500" };

export default function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState({ results: [], unread_count: 0 });
  const [failed, setFailed] = useState(false);
  const ref = useRef(null);

  const load = useCallback(() => notificationService.list().then((d) => { setData(d); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  useEffect(() => {
    const close = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const readAll = async () => { await notificationService.markAllRead(); load(); };
  const readOne = async (n) => { if (!n.is_read) { await notificationService.markRead(n.id); load(); } };

  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((o) => !o)} aria-label="Notifications" className="relative rounded-full p-2 text-slate-600 hover:bg-slate-100">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M18 8a6 6 0 10-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 01-3.4 0" /></svg>
        {data.unread_count > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-5 rounded-full bg-rose-600 px-1 text-center text-[10px] font-bold text-white">{data.unread_count}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-80 max-w-[90vw] rounded-xl border border-slate-200 bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <span className="text-sm font-semibold">Notifications</span>
            {data.unread_count > 0 && <button onClick={readAll} className="text-xs text-indigo-600 hover:underline">Mark all read</button>}
          </div>
          <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
            {failed && <li className="px-4 py-3 text-sm text-rose-600">Could not load notifications.</li>}
            {!failed && !data.results.length && <li className="px-4 py-6 text-center text-sm text-slate-500">You're all caught up.</li>}
            {data.results.map((n) => (
              <li key={n.id} onClick={() => readOne(n)} className={`cursor-pointer px-4 py-3 hover:bg-slate-50 ${n.is_read ? "opacity-60" : ""}`}>
                <div className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${LEVEL[n.level] || LEVEL.INFO}`} />
                  <p className="text-sm font-medium text-slate-800">{n.title}</p>
                </div>
                <p className="mt-0.5 text-xs text-slate-600">{n.message}</p>
                <p className="mt-0.5 text-[10px] text-slate-400">{new Date(n.created_at).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
