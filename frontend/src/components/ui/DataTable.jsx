import { useMemo, useState } from "react";
import EmptyState from "./EmptyState";

export default function DataTable({
  columns,
  rows,
  searchKeys = [],
  pageSize = 10,
  emptyTitle,
  emptyDescription,
  rowKey = "id",
}) {
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(0);

  const filterCols = columns.filter((c) => c.filter);
  const options = useMemo(
    () =>
      Object.fromEntries(
        filterCols.map((c) => [
          c.key,
          [...new Set(rows.map((r) => r[c.key]).filter((v) => v !== null && v !== undefined && v !== ""))].sort(),
        ])
      ),
    [rows, filterCols.length] // eslint-disable-line react-hooks/exhaustive-deps
  );

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return rows.filter((r) => {
      if (needle && !searchKeys.some((k) => String(r[k] ?? "").toLowerCase().includes(needle))) return false;
      return Object.entries(filters).every(([k, v]) => !v || String(r[k]) === v);
    });
  }, [rows, q, filters, searchKeys]);

  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const current = Math.min(page, pages - 1);
  const slice = filtered.slice(current * pageSize, (current + 1) * pageSize);

  if (!rows.length) return <EmptyState title={emptyTitle} description={emptyDescription} />;
  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm">
      {(searchKeys.length > 0 || filterCols.length > 0) && (
        <div className="flex flex-wrap gap-2.5 border-b border-slate-100 bg-slate-50/50 p-3.5">
          {searchKeys.length > 0 && (
            <input
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(0);
              }}
              placeholder="Search records…"
              aria-label="Search table"
              className="min-w-44 flex-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm shadow-2xs transition focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-500/10"
            />
          )}
          {filterCols.map((c) => (
            <select
              key={c.key}
              value={filters[c.key] || ""}
              onChange={(e) => {
                setFilters((f) => ({ ...f, [c.key]: e.target.value }));
                setPage(0);
              }}
              aria-label={`Filter by ${c.header}`}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 shadow-2xs focus:border-indigo-500 focus:outline-none"
            >
              <option value="">All {c.header}</option>
              {options[c.key].map((o) => (
                <option key={o} value={String(o)}>
                  {String(o)}
                </option>
              ))}
            </select>
          ))}
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-slate-100 bg-slate-50/80 text-[11px] font-bold uppercase tracking-wider text-slate-500">
            <tr>
              {columns.map((c) => (
                <th key={c.key} className="whitespace-nowrap px-4 py-3">
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {slice.map((r, i) => (
              <tr key={r[rowKey] ?? i} className="transition-colors hover:bg-indigo-50/30">
                {columns.map((c) => (
                  <td key={c.key} className="whitespace-nowrap px-4 py-3 text-slate-700">
                    {c.render ? c.render(r) : r[c.key] ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
            {!slice.length && (
              <tr>
                <td colSpan={columns.length} className="px-4 py-8 text-center text-slate-400">
                  No matching rows found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/40 px-4 py-2.5 text-xs text-slate-500">
        <span className="font-medium">
          {filtered.length} row{filtered.length === 1 ? "" : "s"}
        </span>
        <div className="flex items-center gap-2">
          <button
            disabled={current === 0}
            onClick={() => setPage(current - 1)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-40"
          >
            Prev
          </button>
          <span className="font-medium text-slate-600">
            Page {current + 1} / {pages}
          </span>
          <button
            disabled={current + 1 >= pages}
            onClick={() => setPage(current + 1)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
