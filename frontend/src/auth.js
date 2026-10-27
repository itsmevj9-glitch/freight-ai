import { jwtDecode } from "jwt-decode";

export function saveSession(access) {
  const p = jwtDecode(access);
  localStorage.setItem("access", access);
  localStorage.setItem("role", p.role || "customer");
  localStorage.setItem("username", p.username || "");
}

export function clearSession() {
  ["access", "role", "username"].forEach((k) => localStorage.removeItem(k));
}

function expired(token) {
  try {
    return jwtDecode(token).exp * 1000 <= Date.now();
  } catch {
    return true;
  }
}

export function isLoggedIn() {
  const t = localStorage.getItem("access");
  if (!t) return false;
  if (expired(t)) {
    clearSession();
    return false;
  }
  return true;
}

export const getRole = () =>
  isLoggedIn() ? localStorage.getItem("role") : null;
export const isAdmin = () => getRole() === "admin";
export const getUsername = () =>
  isLoggedIn() ? localStorage.getItem("username") : "";
