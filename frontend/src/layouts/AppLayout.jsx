import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import NotificationBell from "../components/NotificationBell";
import ChangePasswordModal from "../components/ChangePasswordModal";

function NavIcon({ label }) {
  const key = label.toLowerCase();
  if (key.includes("growth")) {
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <polyline points="23 6 13.5 15.5 8.5 10.5 1 18" />
        <polyline points="17 6 23 6 23 12" />
      </svg>
    );
  }
  if (key.includes("placement")) {
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <rect x="2" y="7" width="20" height="14" rx="2" />
        <path d="M16 7V5a2 2 0 00-2-2h-4a2 2 0 00-2 2v2" />
      </svg>
    );
  }
  if (key.includes("analytics")) {
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <line x1="18" y1="20" x2="18" y2="10" />
        <line x1="12" y1="20" x2="12" y2="4" />
        <line x1="6" y1="20" x2="6" y2="14" />
      </svg>
    );
  }
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
  );
}

function initialsOf(name) {
  const parts = String(name || "U").trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || parts[0]?.[1] || "")).toUpperCase();
}

export default function AppLayout({ roleLabel, nav }) {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [pwd, setPwd] = useState(false);

  const name = [user?.first_name, user?.last_name].filter(Boolean).join(" ") || user?.username;
  const subId = user?.profile?.enrollment_no || user?.profile?.employee_id || user?.username;
  const branchChip = user?.profile?.branch_name || user?.profile?.department_name || roleLabel;
  const initials = initialsOf(name);

  const Sidebar = (
    <nav className="flex h-full flex-col justify-between p-4 text-slate-200">
      <div>
        <div className="mb-7 flex items-center gap-3 px-2 pt-1">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-extrabold text-white shadow-lg shadow-indigo-500/30">
            CQ
          </div>
          <div>
            <p className="text-lg font-extrabold tracking-tight text-white">
              Campus<span className="text-indigo-400">IQ</span>
            </p>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-indigo-300/80">{roleLabel}</p>
          </div>
        </div>

        <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Workspace</p>
        <div className="space-y-1">
          {nav.map((n) =>
            n.to ? (
              <NavLink
                key={n.to}
                to={n.to}
                end
                onClick={() => setOpen(false)}
                className={({ isActive }) =>
                  `group flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all ${
                    isActive
                      ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-md shadow-indigo-950/50"
                      : "text-slate-300 hover:bg-white/5 hover:text-white"
                  }`
                }
              >
                <NavIcon label={n.label} />
                <span>{n.label}</span>
              </NavLink>
            ) : (
              <a
                key={n.href}
                href={n.href}
                onClick={() => setOpen(false)}
                className="flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-slate-300 transition hover:bg-white/5 hover:text-white"
              >
                <NavIcon label={n.label} />
                <span>{n.label}</span>
              </a>
            )
          )}
        </div>
      </div>

      {/* Bottom Identity Card */}
      <div className="rounded-2xl border border-white/10 bg-white/5 p-3.5 backdrop-blur-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-500/20 text-sm font-bold text-indigo-200 ring-1 ring-indigo-400/30">
            {initials}
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-white">{name}</p>
            <p className="truncate font-mono text-[11px] text-indigo-300">{subId}</p>
          </div>
        </div>
        <p className="mt-2 truncate border-t border-white/10 pt-2 text-[11px] text-slate-400">{branchChip}</p>
      </div>
    </nav>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[17rem_1fr]">
      <aside className="hidden border-r border-slate-800/80 bg-slate-950 lg:block">{Sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" onClick={() => setOpen(false)}>
          <div className="absolute inset-0 bg-slate-950/60 backdrop-blur-xs" />
          <aside className="relative h-full w-72 bg-slate-950 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            {Sidebar}
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200/80 bg-white/85 px-4 py-3 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3">
            <button
              className="rounded-xl p-2 text-slate-600 transition hover:bg-slate-100 lg:hidden"
              onClick={() => setOpen(true)}
              aria-label="Open menu"
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <line x1="3" y1="6" x2="21" y2="6" />
                <line x1="3" y1="12" x2="21" y2="12" />
                <line x1="3" y1="18" x2="21" y2="18" />
              </svg>
            </button>
            <div className="hidden items-center gap-3 sm:flex">
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-indigo-600 to-violet-600 text-xs font-bold text-white shadow-sm">
                {initials}
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">
                  {name}
                  {subId && subId !== name && (
                    <span className="ml-2 rounded-md bg-indigo-50 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-700">
                      {subId}
                    </span>
                  )}
                </p>
                <p className="text-xs text-slate-500">IIST Indore · {roleLabel} Portal</p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <NotificationBell />
            <button
              onClick={() => setPwd(true)}
              className="rounded-xl px-3 py-1.5 text-sm font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
            >
              Password
            </button>
            <button
              onClick={logout}
              className="rounded-xl border border-slate-200 bg-white px-3.5 py-1.5 text-sm font-medium text-slate-700 shadow-2xs transition hover:border-slate-300 hover:bg-slate-50"
            >
              Sign out
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 space-y-8 p-4 sm:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
      <ChangePasswordModal
        open={pwd}
        onClose={() => setPwd(false)}
        onChanged={() => {
          setPwd(false);
          logout();
        }}
      />
    </div>
  );
}
