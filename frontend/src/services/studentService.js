import api from "./api";

export const studentService = {
  dashboard: () => api.get("/dashboard/student/").then((r) => r.data),
  absentRecords: () => api.get("/attendance/me/records/", { params: { status: "ABSENT" } }).then((r) => r.data),
  attendanceSummary: () => api.get("/attendance/me/summary/").then((r) => r.data),
  corrections: () => api.get("/attendance/corrections/", { params: { page_size: 20 } }).then((r) => r.data.results),
  requestCorrection: (body) => api.post("/attendance/corrections/", body).then((r) => r.data),
};
