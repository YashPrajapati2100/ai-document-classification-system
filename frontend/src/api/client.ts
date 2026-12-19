import axios from "axios";

// The app runs in open mode by default, with no sign-in. Changes made with a cookie session still echo the CSRF cookie
// in a header, as the server requires for cookie sessions.
const CSRF_COOKIE = "dcc_csrf";
const CSRF_HEADER = "X-CSRF-Token";
const CHANGES = new Set(["post", "put", "patch", "delete"]);

let bearerToken: string | null = null; // for scripts and tests only

export function setBearerToken(token: string | null) {
  bearerToken = token;
}

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000",
  withCredentials: true,
});

function readCookie(name: string): string {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : "";
}

api.interceptors.request.use((config) => {
  if (bearerToken) config.headers.Authorization = `Bearer ${bearerToken}`;
  if (CHANGES.has((config.method ?? "get").toLowerCase())) {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) config.headers[CSRF_HEADER] = csrf;
  }
  return config;
});

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d: { msg: string }) => d.msg).join("; ");
    return error.response
      ? `The server returned ${error.response.status}.`
      : "Cannot reach the server. Check that the API is running.";
  }
  return "Something went wrong. Try again.";
}
