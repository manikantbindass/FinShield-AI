export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

export type Profile = {
  id: string;
  org_id: string;
  email: string;
  role: string;
  permissions: string[];
  csrf_cookie: string;
};

export async function api<T>(path: string, options: { method?: string; body?: unknown; profile?: Profile } = {}): Promise<T> {
  const headers = new Headers();
  const method = options.method || "GET";
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (options.profile) {
    const prefix = options.profile.csrf_cookie + "=";
    const cookie = document.cookie.split(";").map((value) => value.trim()).find((value) => value.startsWith(prefix));
    if (cookie) headers.set("X-CSRF-Token", cookie.slice(prefix.length));
  }
  const response = await fetch("/api/v1" + path, {
    method, headers, body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof data.detail === "string" ? data.detail :
      Array.isArray(data.detail) ? data.detail.map((entry: { msg?: string }) => entry.msg || "Invalid input").join(". ") : "Request failed");
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}
