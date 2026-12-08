import api from "./api";

export const placementService = {
  drives: (params = {}) => api.get("/placements/drives/", { params: { page_size: 100, ...params } }).then((r) => r.data.results),
  apply: (id) => api.post(`/placements/drives/${id}/apply/`).then((r) => r.data),
  myApplications: () => api.get("/placements/applications/", { params: { page_size: 100 } }).then((r) => r.data.results),
  createDrive: (body) => api.post("/placements/drives/", body).then((r) => r.data),
  updateDrive: (id, body) => api.patch(`/placements/drives/${id}/`, body).then((r) => r.data),
  applicants: (id, status) => api.get(`/placements/drives/${id}/applicants/`, { params: { page_size: 200, ...(status ? { status } : {}) } }).then((r) => r.data.results),
  bulkStatus: (body) => api.post("/placements/applications/bulk-status/", body).then((r) => r.data),
  companies: () => api.get("/placements/companies/", { params: { page_size: 200 } }).then((r) => r.data.results),
  createCompany: (body) => api.post("/placements/companies/", body).then((r) => r.data),
  branches: () => api.get("/academics/branches/", { params: { page_size: 200 } }).then((r) => r.data.results),
  departments: () => api.get("/academics/departments/", { params: { page_size: 200 } }).then((r) => r.data.results),
};
