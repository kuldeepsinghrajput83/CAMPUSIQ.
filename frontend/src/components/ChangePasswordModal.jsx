import { useState } from "react";
import ModalForm, { Field, inputCls } from "./ui/ModalForm";
import { authService } from "../services/authService";
import { errMsg } from "../utils/errors";

export default function ChangePasswordModal({ open, onClose, onChanged }) {
  const [form, setForm] = useState({ old_password: "", new_password: "", confirm_password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async () => {
    setBusy(true); setError("");
    try {
      await authService.changePassword(form);
      onChanged();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <ModalForm open={open} title="Change password" onClose={onClose} onSubmit={submit} submitting={busy} error={error} submitLabel="Update password">
      <Field label="Current password"><input type="password" required autoComplete="current-password" className={inputCls} value={form.old_password} onChange={set("old_password")} /></Field>
      <Field label="New password"><input type="password" required minLength={8} autoComplete="new-password" className={inputCls} value={form.new_password} onChange={set("new_password")} /></Field>
      <Field label="Confirm new password"><input type="password" required minLength={8} autoComplete="new-password" className={inputCls} value={form.confirm_password} onChange={set("confirm_password")} /></Field>
      <p className="text-xs text-slate-500">You will be signed out everywhere after changing your password.</p>
    </ModalForm>
  );
}
