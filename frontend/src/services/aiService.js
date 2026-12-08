import api from "./api";

export const aiService = {
  riskMe: () => api.get("/ai/risk/me/").then((r) => r.data),
  readinessMe: () => api.get("/ai/readiness/me/").then((r) => r.data),
  advisor: () => api.get("/ai/advisor/me/").then((r) => r.data),
  regenerateAdvisor: () => api.post("/ai/advisor/me/").then((r) => r.data),
  riskSummary: () => api.get("/ai/risk/summary/").then((r) => r.data),
  riskStudents: (params = {}) => api.get("/ai/risk/students/", { params: { page_size: 8, ...params } }).then((r) => r.data),
  readinessSummary: () => api.get("/ai/readiness/summary/").then((r) => r.data),
  scan: () => api.post("/ai/risk/scan/").then((r) => r.data),
  models: () => api.get("/ai/models/").then((r) => r.data),
  train: (name, algorithm) => api.post("/ai/models/train/", { name, ...(algorithm ? { algorithm } : {}) }).then((r) => r.data),
};
