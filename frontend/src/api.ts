import type {
  AppConfig,
  ChangeEntry,
  CredentialsInfo,
  Dictionary,
  ExportImagesBody,
  ExportImagesResult,
  ImportReviewResult,
  LogEntry,
  ProjectInfo,
  ReviewDoc,
  ReviewItems,
  ReviewOverview,
  ReviewBatch,
  RunInfo,
  SampleDetail,
  SampleReviewStatus,
  ScanResult,
} from "./types";

export class ApiError extends Error {
  status: number;
  payload: unknown;
  constructor(status: number, message: string, payload: unknown) {
    super(message);
    this.status = status;
    this.payload = payload;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  const text = await resp.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!resp.ok) {
    const detail =
      (data as { detail?: unknown })?.detail !== undefined
        ? (data as { detail?: unknown }).detail
        : `请求失败（HTTP ${resp.status}）`;
    const msg = typeof detail === "string" ? detail : JSON.stringify(detail);
    throw new ApiError(resp.status, msg, data);
  }
  return data as T;
}

export const api = {
  getProject: () => request<ProjectInfo>("/api/project"),

  saveConfig: (config: Partial<AppConfig>) =>
    request<AppConfig>("/api/config", { method: "POST", body: JSON.stringify(config) }),

  setCredentials: (apiKey: string | null, remember = false) =>
    request<CredentialsInfo>("/api/config/credentials", {
      method: "POST",
      body: JSON.stringify({ api_key: apiKey, remember }),
    }),

  testConnection: () =>
    request<
      | { ok: true; model: string; latency_ms: number }
      | { ok: false; error_class: string; detail: string }
    >("/api/config/test-connection", {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    }),

  getSavedPairs: () => request<ScanResult>("/api/pairs"),

  getReviewBatches: () => request<{ items: ReviewBatch[]; active_batch_id: string | null }>("/api/review-batches"),
  createReviewBatch: (sampleIds: string[], label: string) => request<ReviewBatch>("/api/review-batches", {
    method: "POST", body: JSON.stringify({ sample_ids: sampleIds, label }),
  }),
  activateReviewBatch: (batchId: string | null) => request<{ active_batch_id: string | null }>("/api/review-batches/activate", {
    method: "POST", body: JSON.stringify({ batch_id: batchId }),
  }),
  deleteReviewBatch: (batchId:string) => request<{deleted:boolean}>(`/api/review-batches/${encodeURIComponent(batchId)}`, {method:'DELETE'}),

  validateWork: (id: string, items: ReviewItems) => request<SampleDetail["latest_response"] extends null ? never : {ok: boolean; schema_errors: string[]; semantic_errors: string[];semantic_warnings:string[]}>(`/api/samples/${encodeURIComponent(id)}/validate`, {method: "POST", body: JSON.stringify(items)}),

  scanPairs: () => request<ScanResult>("/api/pairs/scan", { method: "POST", body: "{}" }),

  getDictionary: (packId?:string) => request<Dictionary>("/api/dictionary"+(packId?"?pack_id="+encodeURIComponent(packId):"")),

  getSample: (sampleId: string) =>
    request<SampleDetail>(`/api/samples/${encodeURIComponent(sampleId)}`),

  imageUrl: (imageId: string) => `/api/images/${encodeURIComponent(imageId)}`,

  createRun: (sampleIds: string[], note = "",expectedModel?:string) =>
    request<{ run_id: string; queued: number; skipped: { sample_id: string; reason: string }[] }>(
      "/api/runs",
      { method: "POST", body: JSON.stringify({ sample_ids: sampleIds, note,expected_model:expectedModel }) }
    ),

  getRun: (runId: string) => request<RunInfo>(`/api/runs/${encodeURIComponent(runId)}`),

  runAction: (runId: string, action: "pause" | "resume" | "cancel") =>
    request<Record<string, unknown>>(`/api/runs/${encodeURIComponent(runId)}/${action}`, {
      method: "POST",
      body: "{}",
    }),

  retryRunItem: (runId: string, sampleId: string) =>
    request<Record<string, unknown>>(`/api/runs/${encodeURIComponent(runId)}/retry`, {
      method: "POST",
      body: JSON.stringify({ sample_id: sampleId }),
    }),

  putReview: (
    sampleId: string,
    body: {
      revision: number;
      reviewer: string;
      sample_review_status: SampleReviewStatus;
      status_reason: string;
      draft: boolean;
      items: ReviewItems;
      changes: ChangeEntry[];
      source_version_id?: number;
      review_action?:string;
      review_mode?:string;
      review_pack_id?:string;
    }
  ) =>
    request<ReviewDoc>(`/api/samples/${encodeURIComponent(sampleId)}/review`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  batchStatus: (
    sampleId: string,
    body: {
      revision: number;
      scope: { instance_ids: string[] };
      status: string;
      reviewer: string;
      reason: string;
    }
  ) =>
    request<{ updated: number; revision: number } & Record<string, unknown>>(
      `/api/samples/${encodeURIComponent(sampleId)}/review/batch-status`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  exportResults: (sampleIds: string[], version: "raw" | "reviewed" | "working", formats: string[], reviewBatchId?:string, includeModelSeeds=false, accessToken='') =>
    request<{ export_id: string; dir: string; files: string[]; skipped: unknown[]; manifest: string }>(
      "/api/exports",
      { method: "POST", headers:{'Content-Type':'application/json','X-Team-Overview-Token':accessToken}, body: JSON.stringify({ sample_ids: sampleIds, version, formats, review_batch_id:reviewBatchId, include_model_seeds:includeModelSeeds }) }
    ),

  exportReviewNotes: (accessToken: string) =>
    request<{count: number; dir: string; files: string[]}>("/api/exports/review-notes", {
      method: "POST", headers: {"Content-Type": "application/json", "X-Team-Overview-Token": accessToken}, body: "{}",
    }),

  exportImages: (body: ExportImagesBody, accessToken='') =>
    request<ExportImagesResult>("/api/exports/images", {
      method: "POST",
      headers:{'Content-Type':'application/json','X-Team-Overview-Token':accessToken},
      body: JSON.stringify(body),
    }),

  latestImageExport: (accessToken='') => request<ExportImagesResult | null>("/api/exports/images/latest",{headers:{'X-Team-Overview-Token':accessToken},cache:'no-store'}),

  openImageExport: (exportId: string, accessToken='') =>
    request<{ ok: boolean; dir: string }>(`/api/exports/images/${encodeURIComponent(exportId)}/open`, {
      method: "POST",
      headers:{'Content-Type':'application/json','X-Team-Overview-Token':accessToken},
      body: "{}",
    }),

  getLogs: (params: { sample_id?: string; run_id?: string; page?: number; page_size?: number }) => {
    const q = new URLSearchParams();
    if (params.sample_id) q.set("sample_id", params.sample_id);
    if (params.run_id) q.set("run_id", params.run_id);
    q.set("page", String(params.page ?? 1));
    q.set("page_size", String(params.page_size ?? 50));
    return request<{ items: LogEntry[]; total: number }>(`/api/logs?${q.toString()}`);
  },

  loadMock: () => request<{ loaded: string[] }>("/api/mock/load", { method: "POST", body: "{}" }),

  pickDirectory: () =>
    request<{ path: string | null }>("/api/dialog/pick-directory", { method: "POST", body: "{}" }),

  getReviewOverview: (token:string) => request<ReviewOverview>("/api/reviews/overview",{headers:{'Content-Type':'application/json','X-Team-Overview-Token':token},cache:'no-store'}),
  unlockReviewOverview:(password:string)=>request<{token:string}>('/api/reviews/overview/unlock',{method:'POST',body:JSON.stringify({password})}),
  lockReviewOverview:(token:string)=>request<{locked:boolean}>('/api/reviews/overview/lock',{method:'POST',headers:{'Content-Type':'application/json','X-Team-Overview-Token':token},body:'{}'}),

  importReviews: (envelopes: object[], force = false) =>
    request<ImportReviewResult>("/api/imports/review", {
      method: "POST",
      body: JSON.stringify({ force, envelopes }),
    }),
};
