import api from "./api";

export const adminService = {
  dashboard: () => api.get("/dashboard/admin/").then((r) => r.data),
  importStudents: (file, dryRun) => {
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", dryRun ? "true" : "false");
    return api.post("/students/import/", form, { headers: { "Content-Type": "multipart/form-data" } }).then((r) => r.data);
  },
  recomputeRankings: () => api.post("/rankings/recompute/", {}).then((r) => r.data),
};
