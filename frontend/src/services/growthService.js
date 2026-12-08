import api from "./api";

const crud = (path) => ({
  list: () => api.get(`/growth/${path}/`, { params: { page_size: 100 } }).then((r) => r.data.results),
  create: (body) => api.post(`/growth/${path}/`, body).then((r) => r.data),
  update: (id, body) => api.patch(`/growth/${path}/${id}/`, body).then((r) => r.data),
  remove: (id) => api.delete(`/growth/${path}/${id}/`),
});

export const growthService = {
  profile: () => api.get("/growth/profile/").then((r) => r.data),
  score: () => api.get("/growth/score/").then((r) => r.data),
  skillCatalog: () => api.get("/growth/skills/", { params: { page_size: 200 } }).then((r) => r.data.results),
  mySkills: crud("my-skills"),
  projects: crud("projects"),
  certifications: crud("certifications"),
  internships: crud("internships"),
  verifications: (status = "PENDING") => api.get("/growth/verifications/", { params: { status } }).then((r) => r.data),
  verify: (type, id, decision, note = "") => api.post(`/growth/${type}s/${id}/verify/`, { decision, note }).then((r) => r.data),
};
