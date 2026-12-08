import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { HOME, useAuth } from "../context/AuthContext";
import { errMsg } from "../utils/errors";

const ROLES = [
  ["STUDENT", "Student"],
  ["FACULTY", "Faculty"],
  ["ADMIN", "Admin"],
];

const ROLE_META = {
  STUDENT: {
    label: "Enrollment Number",
    placeholder: "e.g. 0818CL241105",
    helper: "Enter your IIST RGPV enrollment number (2024–2028 or 2025–2029 batch).",
  },
  FACULTY: {
    label: "Employee ID",
    placeholder: "e.g. FAC001 or FAC_AIML",
    helper: "Sign in with your assigned faculty coordinator ID.",
  },
  ADMIN: {
    label: "Admin Username",
    placeholder: "e.g. admin",
    helper: "Administrator portal for campus-wide management & analytics.",
  },
};

export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [role, setRole] = useState("STUDENT");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={HOME[user.role]} replace />;

  const meta = ROLE_META[role];

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const cleanedUser = role === "STUDENT" ? username.trim().toUpperCase() : username.trim();
      const me = await login(cleanedUser, password, role);
      navigate(HOME[me.role], { replace: true });
    } catch (err) {
      setError(
        err?.response?.status === 401
          ? "Invalid credentials for the selected role. Check your ID/password and selected tab."
          : errMsg(err)
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative flex min-h-screen bg-slate-950 text-slate-900">
      {/* Left Premium Brand Showcase (Desktop) */}
      <div className="relative hidden flex-1 flex-col justify-between overflow-hidden bg-gradient-to-br from-slate-950 via-indigo-950 to-violet-950 p-12 text-white lg:flex">
        {/* Ambient Glow Orbs */}
        <div className="pointer-events-none absolute -left-24 -top-24 h-96 w-96 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 right-0 h-96 w-96 rounded-full bg-violet-500/20 blur-3xl" />

        <div className="relative z-10 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-lg font-extrabold shadow-lg shadow-indigo-500/30">
            CQ
          </div>
          <div>
            <p className="text-xl font-extrabold tracking-tight">
              Campus<span className="text-indigo-400">IQ</span>
            </p>
            <p className="text-xs font-medium text-indigo-200/80">IIST Indore · College Code 0818</p>
          </div>
        </div>

        <div className="relative z-10 max-w-lg space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-indigo-400/30 bg-indigo-500/10 px-3.5 py-1.5 text-xs font-semibold text-indigo-200 backdrop-blur">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            2024–2028 &amp; 2025–2029 Batches Active
          </div>
          <h2 className="text-4xl font-extrabold leading-tight tracking-tight">
            Academic, Growth &amp; Placement Intelligence in One Unified Portal.
          </h2>
          <p className="text-base leading-relaxed text-slate-300">
            Track semester SGPA &amp; CGPA, attendance analytics, AI placement readiness, verified skills, and live campus drives tailored to your branch and batch.
          </p>

          <div className="grid grid-cols-2 gap-4 pt-2">
            {[
              { title: "1,976+ Students", sub: "9 B.Tech Branches · IIST" },
              { title: "AI Risk & Advisor", sub: "Smart Study & Career Plans" },
              { title: "Auto-Eligibility", sub: "Live Campus Placement Drives" },
              { title: "Verified Reports", sub: "One-Click Transcript & Résumé" },
            ].map((item) => (
              <div
                key={item.title}
                className="rounded-2xl border border-white/10 bg-white/5 p-4 backdrop-blur-sm transition hover:bg-white/10"
              >
                <p className="text-sm font-bold text-white">{item.title}</p>
                <p className="mt-0.5 text-xs text-slate-300">{item.sub}</p>
              </div>
            ))}
          </div>
        </div>

        <p className="relative z-10 text-xs text-slate-400">
          Indore Institute of Science &amp; Technology (RGPV) · CampusIQ Platform
        </p>
      </div>

      {/* Right Authentication Panel */}
      <div className="flex w-full flex-col items-center justify-center bg-slate-50 px-4 py-10 sm:px-8 lg:w-[520px] lg:flex-none">
        <div className="w-full max-w-md space-y-6">
          {/* Mobile Brand Header */}
          <div className="flex items-center justify-center gap-3 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-base font-extrabold text-white shadow-md">
              CQ
            </div>
            <div>
              <h1 className="text-2xl font-extrabold text-slate-900">
                Campus<span className="text-indigo-600">IQ</span>
              </h1>
              <p className="text-xs text-slate-500">IIST Indore (0818)</p>
            </div>
          </div>

          <div className="rounded-3xl border border-slate-200/80 bg-white p-7 shadow-xl shadow-slate-200/60 sm:p-9">
            <div>
              <h2 className="text-2xl font-bold tracking-tight text-slate-900">Sign in</h2>
              <p className="mt-1 text-sm text-slate-500">Select your role to access your CampusIQ workspace.</p>
            </div>

            {/* Segmented Role Tabs */}
            <div
              className="mt-6 grid grid-cols-3 gap-1.5 rounded-2xl bg-slate-100 p-1.5"
              role="tablist"
              aria-label="Select portal role"
            >
              {ROLES.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  aria-selected={role === value}
                  onClick={() => {
                    setRole(value);
                    setError("");
                  }}
                  className={`rounded-xl py-2.5 text-sm font-semibold transition-all ${
                    role === value
                      ? "bg-white text-indigo-700 shadow-sm ring-1 ring-slate-200/80"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <form onSubmit={submit} className="mt-6 space-y-4">
              {error && (
                <div
                  className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700"
                  role="alert"
                >
                  <span className="mt-0.5 text-rose-500">●</span>
                  <span>{error}</span>
                </div>
              )}

              <label className="block text-sm">
                <span className="mb-1.5 block font-semibold text-slate-700">{meta.label}</span>
                <input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder={meta.placeholder}
                  required
                  autoComplete="username"
                  autoFocus
                  className={`w-full rounded-xl border border-slate-300 bg-slate-50/50 px-3.5 py-2.5 text-sm text-slate-900 transition placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-4 focus:ring-indigo-500/15 ${
                    role === "STUDENT" ? "font-mono uppercase tracking-wide" : ""
                  }`}
                />
                <span className="mt-1 block text-xs text-slate-400">{meta.helper}</span>
              </label>

              <label className="block text-sm">
                <span className="mb-1.5 block font-semibold text-slate-700">Password</span>
                <div className="relative">
                  <input
                    type={showPwd ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    required
                    autoComplete="current-password"
                    className="w-full rounded-xl border border-slate-300 bg-slate-50/50 py-2.5 pl-3.5 pr-11 text-sm text-slate-900 transition placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-4 focus:ring-indigo-500/15"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd((v) => !v)}
                    aria-label={showPwd ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
                  >
                    {showPwd ? (
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M17.94 17.94A10.07 10.07 0 0112 20c-7 0-11-8-11-8a18.45 18.45 0 015.06-5.94M9.9 4.24A9.12 9.12 0 0112 4c7 0 11 8 11 8a18.5 18.5 0 01-2.16 3.19m-6.72-1.07a3 3 0 11-4.24-4.24" />
                        <line x1="1" y1="1" x2="23" y2="23" />
                      </svg>
                    ) : (
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                        <circle cx="12" cy="12" r="3" />
                      </svg>
                    )}
                  </button>
                </div>
              </label>

              <button
                disabled={busy}
                className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:from-indigo-700 hover:to-violet-700 focus:outline-none focus:ring-4 focus:ring-indigo-500/30 disabled:opacity-60"
              >
                {busy && <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />}
                {busy ? "Signing in…" : `Sign in as ${role.charAt(0) + role.slice(1).toLowerCase()}`}
              </button>
            </form>

            {role === "STUDENT" && (
              <div className="mt-5 rounded-xl border border-indigo-100 bg-indigo-50/70 px-3.5 py-2.5 text-xs text-indigo-800">
                <span className="font-semibold">First-time login?</span> Use your enrollment number with the default password{" "}
                <code className="rounded bg-white px-1.5 py-0.5 font-semibold text-indigo-700 shadow-xs">Campus@123</code>, then update it anytime from the top bar.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
