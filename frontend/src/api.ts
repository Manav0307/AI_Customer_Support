export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code = "") {
    super(message);
  }
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = await response.json().then((b) => b.detail, () => null);
    const message = typeof detail === "string" ? detail : detail?.message;
    throw new ApiError(message ?? "Something went wrong. Please try again.", response.status, detail?.code);
  }
  return response.json();
}

export function query(values: Record<string, string | number>): string {
  const used = Object.entries(values).filter(([, v]) => v !== "").map(([k, v]) => [k, String(v)]);
  return new URLSearchParams(used).toString();
}
