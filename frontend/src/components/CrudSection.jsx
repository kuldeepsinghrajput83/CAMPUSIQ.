import { useState } from "react";
import useAsync from "../hooks/useAsync";
import { errMsg } from "../utils/errors";
import DataTable from "./ui/DataTable";
import LoadingState from "./ui/LoadingState";
import ErrorState from "./ui/ErrorState";
import Badge from "./ui/Badge";
import ModalForm, { Field, inputCls } from "./ui/ModalForm";

/** Generic add/edit/delete list. fields: [{name,label,type,required,show,badge,options,placeholder,span}] */
export default function CrudSection({ title, hint, service, fields, onChange, itemLabel = "item" }) {
  const list = useAsync(service.list, [service]);
  const formFields = fields.filter((f) => !f.readOnly);
  const [editing, setEditing] = useState(null); // null | {} (new) | row
  const [form, setForm] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [rowError, setRowError] = useState("");

  const open = (row) => {
    setError("");
    setEditing(row || {});
    setForm(Object.fromEntries(formFields.map((f) => [f.name, row?.[f.name] ?? ""])));
  };
  const payload = () =>
    Object.fromEntries(formFields.map((f) => {
      const v = form[f.name];
      return [f.name, f.type === "date" && v === "" ? null : v];
    }));
  const done = () => { list.reload(); onChange?.(); };
  const submit = async () => {
    setBusy(true); setError("");
    try {
      if (editing.id) await service.update(editing.id, payload());
      else await service.create(payload());
      setEditing(null); done();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };
  const remove = async (row) => {
    if (!window.confirm(`Delete this ${itemLabel}?`)) return;
    setRowError("");
    try { await service.remove(row.id); done(); } catch (e) { setRowError(errMsg(e)); }
  };

  const columns = [
    ...fields.filter((f) => f.show).map((f) => ({
      key: f.name, header: f.label,
      render: f.badge ? (r) => <Badge status={r[f.name]} /> : f.truncate ? (r) => <span className="block max-w-xs truncate" title={r[f.name]}>{r[f.name] || "—"}</span> : undefined,
    })),
    { key: "actions", header: "", render: (r) => (
      <span className="flex gap-2">
        <button onClick={() => open(r)} className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-50">Edit</button>
        <button onClick={() => remove(r)} className="rounded border border-rose-300 px-2 py-1 text-xs text-rose-700 hover:bg-rose-50">Delete</button>
      </span>) },
  ];

  return (
    <section className="space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div><h2 className="text-lg font-semibold text-slate-900">{title}</h2>{hint && <p className="text-xs text-slate-500">{hint}</p>}</div>
        <button onClick={() => open()} className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700">+ Add</button>
      </div>
      {rowError && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">{rowError}</p>}
      {list.loading ? <LoadingState /> : list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : (
        <DataTable rows={list.data} columns={columns} pageSize={5} emptyTitle={`No ${itemLabel}s yet`} emptyDescription={`Use “Add” to record your first ${itemLabel}.`} />
      )}
      <ModalForm open={!!editing} title={`${editing?.id ? "Edit" : "Add"} ${itemLabel}`} onClose={() => setEditing(null)} onSubmit={submit} submitting={busy} error={error}>
        <div className="grid gap-3 sm:grid-cols-2">
          {formFields.map((f) => (
            <div key={f.name} className={f.type === "textarea" ? "sm:col-span-2" : ""}>
              <Field label={`${f.label}${f.required ? " *" : ""}`}>
                {f.type === "textarea" ? (
                  <textarea rows={3} maxLength={1000} className={inputCls} value={form[f.name] ?? ""} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} />
                ) : f.type === "select" ? (
                  <select required={f.required} className={inputCls} value={form[f.name] ?? ""} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}>
                    {f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                ) : (
                  <input type={f.type || "text"} required={f.required} placeholder={f.placeholder} className={inputCls} value={form[f.name] ?? ""} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} />
                )}
              </Field>
            </div>
          ))}
        </div>
        {editing?.verification_status && editing.id && <p className="text-xs text-slate-500">Editing key details of a verified entry sends it back for faculty verification.</p>}
      </ModalForm>
    </section>
  );
}
