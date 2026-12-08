function flatten(o, prefix = "") {
  if (o == null) return "";
  if (typeof o !== "object") return `${prefix}${o}`;
  return Object.entries(o)
    .map(([k, v]) => {
      const label = /^\d+$/.test(k) || k === "non_field_errors" || k === "detail" ? prefix : `${k}: `;
      return flatten(v, label);
    })
    .filter(Boolean)
    .join(" ");
}

export function errMsg(e, fallback = "Something went wrong. Please try again.") {
  const d = e?.response?.data;
  if (!d) return e?.message === "Network Error" ? "Cannot reach the server." : e?.message || fallback;
  if (typeof d === "string") return d.slice(0, 300);
  return flatten(d).slice(0, 500) || fallback;
}

export const fmt = (v, digits = 2) => (v === null || v === undefined ? "—" : Number(v).toFixed(digits));
export const today = () => new Date().toISOString().slice(0, 10);
