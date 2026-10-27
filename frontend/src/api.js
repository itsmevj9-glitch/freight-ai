import axios from "axios";
import { clearSession } from "./auth";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "http://localhost:8000/api/",
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("access");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// An expired or invalid token sends the user to login. A wrong password on the login form does not.
api.interceptors.response.use(
  (r) => r,
  (err) => {
    const url = err.config?.url || "";
    if (
      err.response?.status === 401 &&
      !url.includes("login") &&
      !url.includes("register")
    ) {
      clearSession();
      window.location.assign("/login");
    }
    return Promise.reject(err);
  },
);

export default api;
