import type {
  AnalyticsSummary,
  CctvProbeResponse,
  CurrentSessionStatus,
  PantauSemarCatalog,
  PipelineConfig,
  SessionSummary,
  StartSessionPayload,
  UploadVideoResponse,
  VideoSourceItem,
} from "../types/traffic";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      if (typeof payload?.detail === "string") {
        detail = payload.detail;
      } else if (Array.isArray(payload?.detail) && payload.detail.length > 0) {
        detail = payload.detail
          .map((item: { loc?: string[]; msg?: string }) =>
            item.loc ? `${item.loc.slice(1).join(".")}: ${item.msg}` : item.msg
          )
          .join("; ");
      }
    } catch {
      // Ignore non-JSON error responses.
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function getStreamVideoUrl(cacheKey?: number): string {
  const suffix = cacheKey !== undefined ? `?t=${cacheKey}` : "";
  return `${API_BASE}/api/stream/video${suffix}`;
}

export function getLatestFrameUrl(cacheKey?: number): string {
  const suffix = cacheKey !== undefined ? `?t=${cacheKey}` : "";
  return `${API_BASE}/api/stream/frame${suffix}`;
}

export function getSourcePreviewUrl(source: string, sourceType: string): string {
  const query = new URLSearchParams({
    source,
    source_type: sourceType,
  });
  return `${API_BASE}/api/sources/preview?${query.toString()}`;
}

export function formatSourceOptionLabel(src: VideoSourceItem): string {
  const sizePart =
    src.size_bytes !== null && src.size_bytes > 0
      ? ` (${(src.size_bytes / (1024 * 1024)).toFixed(1)} MB)`
      : "";
  if (src.source_type === "webcam") return `Live Camera: ${src.label}`;
  if (src.source_type === "cctv") return `CCTV: ${src.label}`;
  if (src.source_type === "upload") return `Uploaded: ${src.label}${sizePart}`;
  return `Sample: ${src.label}${sizePart}`;
}

export function getWebSocketUrl(): string {
  if (API_BASE) {
    return `${API_BASE.replace(/^http/, "ws")}/ws/live`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/live`;
}

export function getCsvExportUrl(params: {
  session_id?: number | null;
  start_date?: string;
  end_date?: string;
}): string {
  const query = new URLSearchParams();
  if (params.session_id) query.set("session_id", String(params.session_id));
  if (params.start_date) query.set("start_date", params.start_date);
  if (params.end_date) query.set("end_date", params.end_date);
  const qs = query.toString();
  return `${API_BASE}/api/analytics/export/csv${qs ? `?${qs}` : ""}`;
}

export const api = {
  getCurrentSession: () => requestJson<CurrentSessionStatus>("/api/sessions/current"),
  startSession: (payload: StartSessionPayload) =>
    requestJson<CurrentSessionStatus>("/api/sessions/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopSession: () =>
    requestJson<CurrentSessionStatus>("/api/sessions/stop", {
      method: "POST",
    }),
  resetSession: () =>
    requestJson<CurrentSessionStatus>("/api/sessions/reset", {
      method: "POST",
    }),
  listSources: async (): Promise<VideoSourceItem[]> => {
    const res = await requestJson<{ sources: VideoSourceItem[] }>("/api/sources");
    return res.sources;
  },
  uploadVideo: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return requestJson<UploadVideoResponse>("/api/sources/upload", {
      method: "POST",
      body: form,
    });
  },
  probeCctv: (stream_url: string) =>
    requestJson<CctvProbeResponse>("/api/sources/cctv/probe", {
      method: "POST",
      body: JSON.stringify({ stream_url }),
    }),
  createCctv: (name: string, stream_url: string, verify_connection = true) =>
    requestJson<VideoSourceItem>("/api/sources/cctv", {
      method: "POST",
      body: JSON.stringify({ name, stream_url, verify_connection }),
    }),
  deleteCctv: (cctvId: number) =>
    requestJson<void>(`/api/sources/cctv/${cctvId}`, { method: "DELETE" }),
  listPantauSemar: (params: { category: string; page: number; q?: string }) => {
    const query = new URLSearchParams({ category: params.category, page: String(params.page) });
    if (params.q) query.set("q", params.q);
    return requestJson<PantauSemarCatalog>(`/api/sources/pantausemar?${query.toString()}`);
  },
  getConfig: () => requestJson<PipelineConfig>("/api/config"),
  updateConfig: (patch: Partial<PipelineConfig>) =>
    requestJson<PipelineConfig>("/api/config", {
      method: "PUT",
      body: JSON.stringify(patch),
    }),
  resetConfig: () =>
    requestJson<PipelineConfig>("/api/config/reset", {
      method: "POST",
    }),
  listAnalyticsSessions: (params?: { start_date?: string; end_date?: string; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return requestJson<SessionSummary[]>(`/api/analytics/sessions${qs ? `?${qs}` : ""}`);
  },
  deleteAnalyticsSession: (sessionId: number) =>
    requestJson<void>(`/api/analytics/sessions/${sessionId}`, {
      method: "DELETE",
    }),
  getAnalyticsSummary: (params?: {
    session_id?: number | null;
    start_date?: string;
    end_date?: string;
  }) => {
    const query = new URLSearchParams();
    if (params?.session_id) query.set("session_id", String(params.session_id));
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    const qs = query.toString();
    return requestJson<AnalyticsSummary>(`/api/analytics/summary${qs ? `?${qs}` : ""}`);
  },
};
