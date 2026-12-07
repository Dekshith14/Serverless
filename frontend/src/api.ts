import type {
  BenchmarkReport,
  ExecutionRecord,
  FunctionPayload,
  FunctionWithExecutions,
  InvocationResponse,
  RuntimeCapabilitiesResponse,
  ServerlessFunction,
  SystemMetrics,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_URL as string | undefined) || "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      const text = await res.text();
      if (text) message = text;
    }
    throw new Error(message);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  getRuntimes: () => request<RuntimeCapabilitiesResponse>("/system/runtimes"),
  getSystemMetrics: () => request<SystemMetrics>("/metrics/system"),
  getExecutions: (params?: {
    function_id?: number;
    status?: string;
    runtime?: string;
    limit?: number;
    offset?: number;
  }) => {
    const search = new URLSearchParams();
    if (params?.function_id) search.set("function_id", String(params.function_id));
    if (params?.status) search.set("status", params.status);
    if (params?.runtime) search.set("runtime", params.runtime);
    if (params?.limit) search.set("limit", String(params.limit));
    if (params?.offset) search.set("offset", String(params.offset));
    const qs = search.toString();
    return request<{ total: number; items: ExecutionRecord[] }>(
      `/metrics/executions${qs ? `?${qs}` : ""}`
    );
  },
  listFunctions: () => request<ServerlessFunction[]>("/functions/"),
  getFunction: (id: number) => request<FunctionWithExecutions>(`/functions/${id}`),
  createFunction: (payload: FunctionPayload) =>
    request<ServerlessFunction>("/functions/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateFunction: (id: number, payload: FunctionPayload) =>
    request<ServerlessFunction>(`/functions/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteFunction: (id: number) =>
    request<void>(`/functions/${id}`, { method: "DELETE" }),
  executeFunction: (id: number, payload: unknown, runtime?: string) => {
    const qs = runtime ? `?runtime=${encodeURIComponent(runtime)}` : "";
    return request<InvocationResponse>(`/functions/${id}/execute${qs}`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    });
  },
  runBenchmark: (
    id: number,
    payload: unknown,
    iterations: number,
    runtimes?: string[]
  ) =>
    request<BenchmarkReport>(`/functions/${id}/benchmark`, {
      method: "POST",
      body: JSON.stringify({ payload: payload ?? {}, iterations, runtimes }),
    }),
};
