export type ReviewStage='unreviewed'|'first_reviewed'|'second_reviewed';
// 契约类型定义（以 docs/前后端接口约定.md 为准）

export interface DictionaryInfo {
  version: string;
  sha256: string;
  object_count: number;
  type_count: number;
  attribute_count: number;
  rv_count: number;
  path: string;
}

export interface PreprocessConfig {
  mode: "original" | "long_edge";
  long_edge: number;
}

export interface AppConfig {
  pipeline_mode: "single" | "two_step";
  clean_dir: string;
  boundary_dir: string;
  model: string;
  base_url: string;
  temperature: number;
  max_tokens: number;
  timeout_sec: number;
  max_requests_per_run: number;
  concurrency: number;
  reviewer?: string;
  last_sample_id?: string;
  active_review_batch_id?: string | null;
  preprocess: PreprocessConfig;
}

export interface CredentialsInfo {
  configured: boolean;
  remembered?: boolean;
  error?: string | null;
  source: "windows_encrypted" | "ui" | "env:QIANWEN_API_KEY" | "env:DASHSCOPE_API_KEY" | null;
}

export interface ProjectInfo {
  project_name: string;
  last_run_id?: string | null;
  dictionary: DictionaryInfo;
  schema: { id: string; sha256: string; path: string };
  prompt: { version: string; sha256: string; path: string };
  manifest: {
    available: boolean;
    version: number;
    sha256: string;
    active_count: number;
    path: string;
  };
  config: AppConfig;
  credentials: CredentialsInfo;
  results_dir: string;
  db_path: string;
}

export type RunState = "none" | "queued" | "running" | "failed" | "attention" | "done" | "reviewed";

export interface PairItem {
  review_stage?: ReviewStage;
  sample_id: string;
  clean_image_id: string;
  boundary_image_id: string;
  clean_path: string;
  boundary_path: string;
  clean_size: [number, number];
  boundary_size: [number, number];
  clean_sha256: string;
  boundary_sha256: string;
  in_manifest: boolean;
  scene_id: string;
  building_name: string;
  status: string;
  run_state: RunState;
  latest_run_id: string | null;
  latest_version_id: number | null;
}

export type PairErrorKind =
  | "missing_clean"
  | "missing_boundary"
  | "duplicate"
  | "size_mismatch"
  | "undecodable"
  | "not_in_manifest";

export interface PairError {
  sample_id: string | null;
  kind: PairErrorKind;
  detail: string;
  files: string[];
}

export interface ScanResult {
  pairs: PairItem[];
  errors: PairError[];
  scanned_at: string;
  total_pairs: number;
}

// ---- 字典 ----
export interface DictObject {
  id: string;
  name: string;
  cue?: string;
  exclude?: string;
  mode?: string;
  attribute_ids?: string[];
  candidate_only?: boolean;
  aliases?: string[];
}

export interface DictType {
  id: string;
  name: string;
  o_id?: string;
  parent_id?: string;
  kind?: string;
  rule?: string;
  condition?: string;
  definition?: string;
  boundary?: string;
  aliases?: string[];
  secondary_o_ids?: string[];
  typical_a_ids?: string[];
}

export interface DictAttribute {
  id: string;
  name: string;
  applies?: string;
  values?: string;
  rule?: string;
  unit?: string;
  definition?: string;
  boundary?: string;
}

export interface DictRelationVisual {
  id: string;
  name: string;
  definition?: string;
  participants?: string;
  condition?: string;
  exclude?: string;
  attribute_ids?: string[];
  semantic_mode: string;
  roles: RuleRole[];
  checks: {key:string;label:string}[];
  branches_allowed: string[];
  boundary?: string;
}
export interface RuleRole {id:string;role:string;participants:string[];min_count:number;max_count:number|null;coding_min_count:number;evidence_min_count:number;encoding_state:string;original:string;explicit_required?:boolean;evidence_required?:boolean;accepts_group_annotation?:boolean}

export interface Dictionary {
  explanations: {version:string;sha256:string;entries:Record<string,TermExplanation>;attributeRecordingRule:string};
  compatible_t: Record<string,string>;
  dictionary_version: string;
  objects: DictObject[];
  types: DictType[];
  attributes: DictAttribute[];
  relations_visual: DictRelationVisual[];
  rules: unknown[];
  [key: string]: unknown;
}

export interface TermExplanation {id:string;name:string;plainDescription:string;traditionalBackground:string}

// ---- 复核工作文档 ----
export type Granularity = "single" | "collection" | "spatial_envelope";
export type ObsStatus = "OBS" | "NV" | "UNK" | "NA";
export type ItemReviewStatus =
  | "pending"
  | "confirmed"
  | "modified_confirmed"
  | "need_more_images"
  | "rejected";
export type SampleReviewStatus = ItemReviewStatus;

export type Region = [number, number, number, number];

export interface WorkAttribute {
  a_id: string;
  value: string | number | null;
  observation_status: ObsStatus;
  evidence: string;
  item_review_status?: ItemReviewStatus;
}

export interface ResearchUse {
  analysis_role?: "undecided" | "comparison_candidate" | "context" | "excluded";
  reference_note?: string;
  reference_basis?: string;
}

export interface WorkObject extends ResearchUse {
  primary_t_id: string | null;
  candidate_t_ids: string[];
  compatible_t_ids?: string[];
  boundary_scope: "in_target" | "spanning" | "out_context";
  boundary_uncertain: boolean;
  extent_note: string;
  collection: {count:number|null;lower_bound:number|null;unit:string;evidence:string;member_ids:string[]};
  parent_instance_id: string | null;
  material_appearance_note: string;
  short_name?: string;
  type_note?: string;
  instance_id: string;
  observed_name: string;
  o_id: string | null;
  candidate_o_ids: string[];
  type_ids: string[];
  granularity: Granularity;
  scope: "within" | "partial" | "uncertain";
  regions: Region[];
  observation_status: ObsStatus;
  mapping_status: "classified" | "unresolved";
  evidence: string;
  attributes: WorkAttribute[];
  review_reason: string;
  item_review_status: ItemReviewStatus;
  deleted: boolean;
  origin: "model" | "human";
  physical_object_id: string | null;
}

export interface WorkRelation extends ResearchUse {
  human_judgment?: {policy:string;scope:'relation_exists';decision_id:string;confirmed_at?:string;reviewer?:string;rule_warnings?:{owner:string;code:string;message:string}[]};
  roles: RoleBinding[];
  branch: string;
  checks: {key:string;state:"yes"|"no"|"uncertain";evidence:string}[];
  correspondences: {from_instance_ids:string[];to_instance_ids:string[];evidence:string}[];
  context_dependency?: boolean;
  relation_instance_id: string;
  rv_id: string;
  participants: string[];
  statement: string;
  status: "observed" | "candidate";
  evidence: string;
  attributes: WorkAttribute[];
  review_reason: string;
  item_review_status: ItemReviewStatus;
  deleted: boolean;
  origin: "model" | "human";
  /** 人工走线拐点（0–999 归一化坐标，服务端校验前剥离的关系人工字段） */
  waypoints?: [number, number][];
}
export interface RoleBinding {role_id:string;members:{instance_id:string;order:number|null;evidence:string}[];context_evidence_ids:string[];evidence:string}
export interface ContextEvidence {evidence_id:string;description:string;position:string;boundary_scope:"in_target"|"spanning"|"out_context";regions:Region[]}

export interface ReviewItems {
  pair_check: "matched"|"uncertain"|"mismatch";
  context_evidence: ContextEvidence[];
  provenance?: Record<string,unknown>;
  sample_id: string;
  roi_notes: string;
  roi_polygons: [number, number][][];
  objects: WorkObject[];
  relations: WorkRelation[];
  issues: string[];
}

export interface ReviewDoc {
  review_stage?: ReviewStage;
  source_version_id?: number|null;
  revision: number;
  updated_at: string;
  reviewer: string;
  sample_review_status: SampleReviewStatus;
  status_reason: string;
  draft: boolean;
  items: ReviewItems;
}

export interface ChangeEntry {
  op: "edit" | "add" | "delete" | "status" | "reclassify" | "participants";
  target: string;
  field: string;
  before: unknown;
  after: unknown;
  reason: string;
}

export interface LatestResponse {
  version_id: number;
  run_id: string;
  created_at: string;
  is_mock: boolean;
  request: Record<string, unknown>;
  response_meta: Record<string, unknown>;
  validation: {
    ok?: boolean;
    usable?: boolean;
    outcome?: string;
    schema_ok: boolean;
    schema_errors: string[];
    semantic_errors: string[];
    semantic_warnings: string[];
    truncated: boolean;
  };
  model_response: Record<string, unknown> & Partial<ReviewItems>;
}

export interface SampleDetail {
  sample_id: string;
  pair: PairItem;
  latest_response: LatestResponse | null;
  review: ReviewDoc | null;
  run_state: RunState;
}

// ---- 运行 ----
export interface RunItem {
  sample_id: string;
  status: "queued" | "running" | "done" | "attention" | "failed" | "skipped";
  attempts: number;
  error: string | null;
  version_id: number | null;
  stage?: "preparing" | "instances" | "relations" | "combined" | "validating" | null;
  stage_started_at?: string | null;
}

export interface RunInfo {
  run_id: string;
  status: "queued" | "running" | "paused" | "done" | "failed" | "cancelled";
  created_at: string;
  params: Record<string, unknown>;
  items: RunItem[];
  progress: { total: number; done: number; failed: number; attention: number; skipped: number };
}

export interface LogEntry {
  time?: string;
  action?: string;
  sample_id?: string | null;
  run_id?: string | null;
  detail?: string;
  [key: string]: unknown;
}

// ---- 复核总览 / 复核结果导入（2.2） ----
export interface ReviewOverviewRow {
  review_stage?: ReviewStage;
  sample_id: string;
  scene_id: string;
  building_name: string;
  in_manifest: boolean;
  run_state: RunState;
  reviewer: string;
  sample_review_status: SampleReviewStatus;
  draft: boolean;
  revision: number;
  updated_at: string;
  source: "local" | "imported";
}

export interface ReviewOverview {
  rows: ReviewOverviewRow[];
    reviewer_stats: { reviewer: string; count: number; completed_count:number;unreviewed:number;first_reviewed:number;second_reviewed:number }[];
}

// ---- 导出图片（2.3） ----
export interface ExportImagesBody {
  sample_ids: string[];
  base: "clean" | "boundary";
  version: "reviewed" | "raw";
  boxes: boolean;
  labels: boolean;
  envelopes: boolean;
  boundary_lines: boolean;
  relations: boolean;
  relation_id?: string;
  output_dir?: string;
}

export interface ReviewBatch {
  batch_id: string;
  label: string;
  sample_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface ExportImagesResult {
  export_id: string;
  dir: string;
  files: string[];
  skipped: { sample_id: string; reason: string }[];
}

export interface ImportReviewResult {
  imported: {
    sample_id: string;
    revision: number;
    reviewer: string;
    sample_review_status: SampleReviewStatus;
  }[];
  skipped: { sample_id: string; reason: string }[];
  conflicts: {
    sample_id: string;
    reason: string;
    local_reviewer: string;
    local_updated_at: string;
    imported_reviewer: string;
    imported_updated_at: string;
  }[];
}
