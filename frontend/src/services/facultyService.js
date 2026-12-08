import api from "./api";

export const facultyService = {
  dashboard: () => api.get("/dashboard/faculty/").then((r) => r.data),
  myStudents: () => api.get("/faculty/me/students/", { params: { page_size: 200 } }).then((r) => r.data.results),
  assignmentRoster: (id, assessmentId) =>
    api.get(`/academics/assignments/${id}/students/`, { params: assessmentId ? { assessment: assessmentId } : {} }).then((r) => r.data),
  assessments: (subject, batch) =>
    api.get("/academics/assessments/", { params: { subject, batch, page_size: 100 } }).then((r) => r.data.results),
  createAssessment: (body) => api.post("/academics/assessments/", body).then((r) => r.data),
  submitAttendance: (body) => api.post("/attendance/sessions/", body).then((r) => r.data),
  submitMarks: (body) => api.post("/academics/results/bulk/", body).then((r) => r.data),
  pendingCorrections: () => api.get("/attendance/corrections/", { params: { status: "PENDING", page_size: 50 } }).then((r) => r.data.results),
  reviewCorrection: (id, decision, note = "") => api.post(`/attendance/corrections/${id}/review/`, { decision, note }).then((r) => r.data),
};
