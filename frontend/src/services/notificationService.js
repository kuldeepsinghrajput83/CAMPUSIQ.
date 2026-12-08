import api from "./api";

export const notificationService = {
  list: (params = { page_size: 10 }) => api.get("/notifications/", { params }).then((r) => r.data),
  markRead: (id) => api.post(`/notifications/${id}/read/`).then((r) => r.data),
  markAllRead: () => api.post("/notifications/read-all/").then((r) => r.data),
};
