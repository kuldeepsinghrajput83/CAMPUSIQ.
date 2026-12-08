import axios from "axios";

export const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";
const ACCESS = "campusiq.access";
const REFRESH = "campusiq.refresh";

export const tokens = {
  get access() { return localStorage.getItem(ACCESS); },
  get refresh() { return localStorage.getItem(REFRESH); },
  set(access, refresh) {
    if (access) localStorage.setItem(ACCESS, access);
    if (refresh) localStorage.setItem(REFRESH, refresh);
  },
  clear() {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
  },
};

const api = axios.create({ baseURL: API_BASE, headers: { "Content-Type": "application/json" } });

api.interceptors.request.use((config) => {
  const t = tokens.access;
  if (t) config.headers.Authorization = `Bearer ${t}`;
  return config;
});

let refreshing = null; // single in-flight refresh shared by concurrent 401s

function forceLogout() {
  tokens.clear();
  window.dispatchEvent(new Event("auth:logout"));
}

async function refreshAccess() {
  const refresh = tokens.refresh;
  if (!refresh) throw new Error("no refresh token");
  const { data } = await axios.post(`${API_BASE}/auth/refresh/`, { refresh });
  tokens.set(data.access, data.refresh); // refresh tokens rotate
  return data.access;
}

api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const { response, config } = error;
    const isAuthCall = config?.url?.includes("/auth/login/") || config?.url?.includes("/auth/refresh/");
    if (response?.status !== 401 || !config || config._retried || isAuthCall) {
      if (response?.status === 401 && !config?.url?.includes("/auth/login/")) forceLogout();
      return Promise.reject(error);
    }
    config._retried = true;
    try {
      refreshing = refreshing || refreshAccess().finally(() => { refreshing = null; });
      const access = await refreshing;
      config.headers.Authorization = `Bearer ${access}`;
      return api(config);
    } catch (e) {
      forceLogout(); // auto-logout when refresh fails
      return Promise.reject(error);
    }
  }
);

export default api;
