import api from "./api";

/** Downloads a PDF with the JWT attached (a plain <a href> cannot send the Authorization header). */
export async function downloadPdf(kind) {
  const res = await api.get(`/reports/me/${kind}/`, { responseType: "blob" });
  const match = /filename="?([^";]+)"?/.exec(res.headers["content-disposition"] || "");
  const url = URL.createObjectURL(new Blob([res.data], { type: "application/pdf" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = match ? match[1] : `${kind}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
