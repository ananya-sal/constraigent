/* API client — fetch wrapper with Bearer token injection. */

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

function getToken(): string | null {
  return (
    import.meta.env.VITE_API_TOKEN ??
    localStorage.getItem("dashboard_token")
  );
}

export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(init?.headers as Record<string, string> | undefined),
  };

  const res = await fetch(`${BASE_URL}${path}`, { ...init, headers });

  if (res.status === 401) {
    localStorage.removeItem("dashboard_token");
    throw new Error("Unauthorized — please set a valid API token");
  }
  if (res.status === 403) {
    throw new Error("Forbidden — insufficient permissions");
  }
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }

  return res.json() as Promise<T>;
}

export function buildQueryString(filters: Record<string, string | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, val] of Object.entries(filters)) {
    if (val !== undefined && val !== "") {
      params.set(key, val);
    }
  }
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}
