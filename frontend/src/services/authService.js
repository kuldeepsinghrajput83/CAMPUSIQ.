import api, { tokens } from "./api";

export const authService = {
  async login(username, password, role) {
    const { data } = await api.post("/auth/login/", { username, password, ...(role ? { role } : {}) });
    tokens.set(data.access, data.refresh);
    return data.user;
  },
  async logout() {
    const refresh = tokens.refresh;
    try {
      if (refresh) await api.post("/auth/logout/", { refresh });
    } finally {
      tokens.clear();
    }
  },
  me: () => api.get("/auth/me/").then((r) => r.data),
  changePassword: (body) => api.post("/auth/password/change/", body).then((r) => r.data),
};
