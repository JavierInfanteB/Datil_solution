/** Base API client (fetch-based, 10s timeout). Auth header is attached from the auth store. */
import { useAuthStore } from "../store/auth";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1";
const REQUEST_TIMEOUT_MS = 10_000;
const UPLOAD_TIMEOUT_MS = 60_000;

export class ApiError extends Error {
  readonly status: number;
  /** Parsed JSON body of the failed response (used for row-level ingestion errors only). */
  readonly data: unknown;

  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

/** User-facing message; server details are never surfaced. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "La sesión expiró o las credenciales no son válidas";
    if (error.status === 403) return "No tiene permisos para esta operación";
    if (error.status === 404) return "No se encontró el recurso solicitado";
    if (error.status === 409) return "La operación entra en conflicto con el estado actual";
    if (error.status === 413) return "El archivo excede el tamaño permitido";
    if (error.status === 422) return "Los datos enviados no son válidos";
  }
  return "La solicitud no pudo completarse";
}

async function send(path: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const token = useAuthStore.getState().accessToken;
  const headers = new Headers(init.headers);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  const isForm = typeof FormData !== "undefined" && init.body instanceof FormData;
  if (init.body && !isForm && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    signal: AbortSignal.timeout(timeoutMs),
  });

  if (!response.ok) {
    if (response.status === 401 && token) useAuthStore.getState().clearSession();
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      data = undefined;
    }
    // Generic message only; server details are never surfaced to the user.
    throw new ApiError(response.status, "La solicitud no pudo completarse", data);
  }
  return response;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await send(path, init, REQUEST_TIMEOUT_MS);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Multipart upload (browser sets the boundary header). */
export async function apiUpload<T>(path: string, file: File): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  const response = await send(path, { method: "POST", body }, UPLOAD_TIMEOUT_MS);
  return (await response.json()) as T;
}

export async function apiDownload(path: string): Promise<{ blob: Blob; filename: string }> {
  const response = await send(path, { headers: { Accept: "*/*" } }, UPLOAD_TIMEOUT_MS);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  return { blob: await response.blob(), filename: match?.[1] ?? "export.csv" };
}

export function toQuery(params: Record<string, string | number | boolean | null | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}
