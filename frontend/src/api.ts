import type {
  CommitSummary,
  FixtureItem,
  GroundedAnswer,
  HealthInfo,
  LongitudinalSnapshot,
  RegistryAssay,
  RowOverride,
  StagedImportResponse,
  TelemetrySummary,
} from "./types";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  const headers = new Headers(init?.headers);
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    headers.set("X-LabLens", "1");
  }
  const res = await fetch(url, { ...init, headers });
  if (!res.ok) {
    let code = `HTTP_${res.status}`;
    let message = res.statusText;
    try {
      const data = await res.json();
      if (data?.detail && typeof data.detail === "object") {
        code = data.detail.code || code;
        message = data.detail.message || message;
      } else if (typeof data?.detail === "string") {
        message = data.detail;
      }
    } catch {
      // ignore parse failure
    }
    throw new ApiError(res.status, code, message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthInfo>("/api/health"),
  registry: () => request<RegistryAssay[]>("/api/registry"),
  fixtures: () => request<FixtureItem[]>("/api/fixtures"),
  uploadPdf: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<StagedImportResponse>("/api/ingest/upload", { method: "POST", body: form });
  },
  stageFixture: (filename: string) =>
    request<StagedImportResponse>(`/api/ingest/fixture/${encodeURIComponent(filename)}`, {
      method: "POST",
    }),
  loadAllDemo: () => request<{ loaded: Array<CommitSummary & { filename: string }> }>("/api/demo/load-all", { method: "POST" }),
  commitStage: (stageId: string, overrides: RowOverride[]) =>
    request<CommitSummary>(`/api/stages/${encodeURIComponent(stageId)}/commit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ overrides }),
    }),
  longitudinal: () => request<LongitudinalSnapshot>("/api/longitudinal"),
  brief: () => request<GroundedAnswer>("/api/brief", { method: "POST" }),
  askQa: (question: string) =>
    request<GroundedAnswer>("/api/qa", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }),
  telemetry: () => request<TelemetrySummary>("/api/telemetry"),
  deleteReport: (reportId: string) =>
    request<{ status: string; report_id: string; observations_deleted: number }>(
      `/api/reports/${encodeURIComponent(reportId)}`,
      { method: "DELETE" }
    ),
  reset: () => request<{ status: string }>("/api/reset", { method: "POST" }),
};
