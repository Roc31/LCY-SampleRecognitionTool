import { projectDocument } from './document';
import { create } from "zustand";
import { api, ApiError } from "./api";
import type {
  AppConfig,
  ChangeEntry,
  Dictionary,
  ItemReviewStatus,
  PairError,
  PairItem,
  ProjectInfo,
  ReviewBatch,
  ReviewItems,
  RunInfo,
  RunState,
  SampleDetail,
  SampleReviewStatus,
} from "./types";

export interface LayerFlags {
  boundary: boolean; // 研究边界（roi_polygons）
  boxes: boolean; // 对象框
  names: boolean; // 对象名称标签
  relations: boolean; // 关系线
  effects: boolean; // 视觉效应（V 类关系）
}

const LAYER_KEY = "huizhou.layers.v1";

function loadLayers(): LayerFlags {
  try {
    const raw = localStorage.getItem(LAYER_KEY);
    if (raw) return { ...defaultLayers(), ...(JSON.parse(raw) as Partial<LayerFlags>) };
  } catch {
    /* ignore */
  }
  return defaultLayers();
}
function defaultLayers(): LayerFlags {
  return { boundary: true, boxes: true, names: true, relations: false, effects: false };
}

export type ViewerMode = "clean" | "boundary" | "both";
export type ToolMode = "select" | "draw";

interface UndoEntry {
  doc: ReviewItems;
  changes: ChangeEntry[];
}

interface Toast {
  id: number;
  kind: "info" | "error" | "success";
  text: string;
}

export interface SampleFilters {
  search: string;
  scene: string;
  building: string;
  runState: "" | RunState;
  needReview: boolean;
}

interface StoreState {
  appMode: "review" | "team" | "manage";
  setAppMode: (mode:"review"|"team"|"manage")=>void;
  showAllBoxes:boolean;
  setShowAllBoxes:(v:boolean)=>void;
  openingSample:boolean;
  relationPickTarget:{relationId:string;roleId:string}|null;
  setRelationPickTarget:(target:{relationId:string;roleId:string}|null)=>void;
  previewRelationInstance:(id:string|null)=>void;
  project: ProjectInfo | null;
  dictionary: Dictionary | null;
  configForm: AppConfig | null;
  settingsOpen:boolean;
  setSettingsOpen:(open:boolean)=>void;
  savingConfig: boolean;

  samples: PairItem[];
  pairErrors: PairError[];
  totalPairs: number;
  scanning: boolean;

  filters: SampleFilters;
  selectedIds: Set<string>;
  reviewBatches: ReviewBatch[];
  activeBatchId: string | null;
  createReviewBatch: (ids: string[], label: string) => Promise<boolean>;
  activateReviewBatch: (id: string | null) => Promise<void>;
  deleteReviewBatch: (id:string) => Promise<boolean>;

  currentSampleId: string | null;
  detail: SampleDetail | null;
  workDoc: ReviewItems | null;
  revision: number;
  reviewer: string;
  sampleStatus: SampleReviewStatus;
  statusReason: string;
  dirty: boolean;
  saving: boolean;
  pendingChanges: ChangeEntry[];
  undoStack: UndoEntry[];
  redoStack: UndoEntry[];
  lastUndoKey: string | null;

  selectedInstanceId: string | null;
  overlapCycle: number;
  checkedIds: Set<string>; // 右栏勾选，用于批量确认
  hiddenIds: Set<string>; // 画布中临时隐藏的对象（2.2 功能A）
  lockedIds: Set<string>; // 当前样本中禁止编辑的对象
  selectedRelationId: string | null; // 当前选中的关系（2.3，与对象选中互斥）
  hiddenRelIds: Set<string>; // 画布中临时隐藏的关系（2.3，镜像 hiddenIds）
  lockedRelIds: Set<string>; // 当前样本中禁止编辑的关系
  relationsOnly: boolean; // 仅看关系线：画布不渲染对象框与名称标签（2.3）
  relationDisplayMode: "markers" | "focus" | "overview";
  cardsTab: "objects" | "relations"; // 右栏卡片面板选项卡（2.3）

  layers: LayerFlags;
  viewerMode: ViewerMode;
  toolMode: ToolMode;
  viewOnlyIssues: boolean;
  rightView: "cards" | "table";

  runId: string | null;
  runInfo: RunInfo | null;
  eventSource: EventSource | null;

  toasts: Toast[];

  // actions
  toast: (text: string, kind?: Toast["kind"]) => void;
  dismissToast: (id: number) => void;
  loadProject: () => Promise<void>;
  restoreSession: () => Promise<void>;
  loadDictionary: () => Promise<void>;
  setConfigForm: (patch: Partial<AppConfig>) => void;
  saveConfig: () => Promise<void>;
  scan: () => Promise<void>;
  setFilters: (patch: Partial<SampleFilters>) => void;
  toggleSelect: (id: string, on: boolean) => void;
  selectFiltered: () => void;
  selectAll: () => void;
  clearSelection: () => void;
  filteredSamples: () => PairItem[];

  openSample: (id: string) => Promise<void>;
  mutateDoc: (
    mutator: (doc: ReviewItems) => void,
    change?: ChangeEntry | ChangeEntry[],
    undoKey?: string
  ) => void;
  undo: () => void;
  redo: () => void;
  setSelectedInstance: (id: string | null) => void;
  cycleOverlap: () => void;
  toggleChecked: (id: string, on: boolean) => void;
  hideInstance: (id: string) => void;
  isolateInstance: (id: string) => void;
  showAllInstances: () => void;
  setObjectVisibility: (ids: string[], visible: boolean) => void;
  setObjectLocked: (ids: string[], locked: boolean) => void;
  setSelectedRelation: (id: string | null) => void;
  hideRelation: (id: string) => void;
  isolateRelation: (id: string) => void;
  showAllRelations: () => void;
  setRelationVisibility: (ids: string[], visible: boolean) => void;
  setRelationLocked: (ids: string[], locked: boolean) => void;
  setRelationsOnly: (v: boolean) => void;
  setRelationDisplayMode: (v: "markers" | "focus" | "overview") => void;
  setCardsTab: (t: "objects" | "relations") => void;

  setLayer: (key: keyof LayerFlags, on: boolean) => void;
  allLayersOff: () => void;
  restoreLayers: () => void;
  setViewerMode: (m: ViewerMode) => void;
  setToolMode: (m: ToolMode) => void;
  setViewOnlyIssues: (v: boolean) => void;
  setRightView: (v: "cards" | "table") => void;

  setReviewer: (v: string) => Promise<boolean>;
  setSampleStatus: (s: SampleReviewStatus) => void;
  setStatusReason: (v: string) => void;
  saveReview: (draft: boolean, silent?: boolean, secondReview?: boolean) => Promise<boolean>;
  applyBatchStatus: (status: ItemReviewStatus) => Promise<void>;

  startRun: () => Promise<void>;
  connectRunEvents: (runId: string) => void;
  disconnectRunEvents: () => void;
  runAction: (action: "pause" | "resume" | "cancel") => Promise<void>;
  refreshRun: () => Promise<void>;
  dismissRunPanel: () => void;
  scanQuiet: () => Promise<void>;
}

let toastSeq = 1;
let openingTicket=0;
let sampleSnapshotTicket=0;

function changesLockedItems(before: ReviewItems, after: ReviewItems, objectIds: Set<string>, relationIds: Set<string>): boolean {
  return [...objectIds].some(id => JSON.stringify(before.objects.find(o => o.instance_id === id)) !==
    JSON.stringify(after.objects.find(o => o.instance_id === id))) ||
    [...relationIds].some(id => JSON.stringify(before.relations.find(r => r.relation_instance_id === id)) !==
      JSON.stringify(after.relations.find(r => r.relation_instance_id === id)));
}

/** 从 model_response 初始化复核工作文档 */
export function initWorkDoc(sampleId: string, detail: SampleDetail): ReviewItems {
  const mr=detail.latest_response?.validation.schema_ok ? detail.latest_response.model_response : {};
  const raw=detail.review?.items ?? mr;
  const doc=structuredClone({sample_id:sampleId,roi_notes:'',roi_polygons:[],pair_check:'uncertain',context_evidence:[],objects:[],relations:[],issues:[],...raw}) as ReviewItems;
  for(const o of doc.objects){o.item_review_status??='pending';o.deleted??=false;o.origin??='model';o.physical_object_id??=null;}
  for(const r of doc.relations){r.item_review_status??='pending';r.deleted??=false;r.origin??='model';}
  return projectDocument(doc,useStore.getState().dictionary);
}

export const useStore = create<StoreState>((set, get) => ({
  appMode:"review",setAppMode:(appMode)=>set({appMode,relationPickTarget:null}),
  relationPickTarget:null,
  setRelationPickTarget:(relationPickTarget)=>set({relationPickTarget,toolMode:'select'}),
  previewRelationInstance:(id)=>set({selectedInstanceId:id}),
  showAllBoxes:true,setShowAllBoxes:(showAllBoxes)=>set({showAllBoxes}),openingSample:false,
  settingsOpen:false,setSettingsOpen:(settingsOpen)=>set({settingsOpen}),
  project: null,
  dictionary: null,
  configForm: null,
  savingConfig: false,

  samples: [],
  pairErrors: [],
  totalPairs: 0,
  scanning: false,

  filters: { search: "", scene: "", building: "", runState: "", needReview: false },
  selectedIds: new Set<string>(),
  reviewBatches: [],
  activeBatchId: null,

  createReviewBatch: async (ids, label) => {
    try {
      const batch = await api.createReviewBatch(ids, label);
      set(s => ({ reviewBatches: [batch, ...s.reviewBatches], activeBatchId: batch.batch_id,
        selectedIds: new Set<string>(), filters: { ...s.filters, search: "", scene: "", building: "", runState: "", needReview: false } }));
      if (!get().currentSampleId || !batch.sample_ids.includes(get().currentSampleId!))
        await get().openSample(batch.sample_ids[0]);
      return true;
    } catch (e) { get().toast(`创建批次失败：${(e as Error).message}`, "error"); return false; }
  },

  deleteReviewBatch: async id => {
    try {
      await api.deleteReviewBatch(id);
      set(s=>({reviewBatches:s.reviewBatches.filter(b=>b.batch_id!==id),activeBatchId:s.activeBatchId===id?null:s.activeBatchId}));
      return true;
    } catch(e) {get().toast(`删除批次失败：${(e as Error).message}`,'error');return false;}
  },

  activateReviewBatch: async (id) => {
    if (get().dirty && !(await get().saveReview(true, true))) return;
    try {
      await api.activateReviewBatch(id);
      set(s => ({ activeBatchId: id, selectedIds: new Set<string>(),
        toolMode: "select",
        filters: { ...s.filters, search: "", scene: "", building: "", runState: "", needReview: false } }));
      const batch = get().reviewBatches.find(b => b.batch_id === id);
      if (batch?.sample_ids.length && (!get().currentSampleId || !batch.sample_ids.includes(get().currentSampleId!)))
        await get().openSample(batch.sample_ids[0]);
    } catch (e) { get().toast(`切换批次失败：${(e as Error).message}`, "error"); }
  },

  currentSampleId: null,
  detail: null,
  workDoc: null,
  revision: 0,
  reviewer: "",
  sampleStatus: "pending",
  statusReason: "",
  dirty: false,
  saving: false,
  pendingChanges: [],
  undoStack: [],
  redoStack: [],
  lastUndoKey: null,

  selectedInstanceId: null,
  overlapCycle: 0,
  checkedIds: new Set<string>(),
  hiddenIds: new Set<string>(),
  lockedIds: new Set<string>(),
  selectedRelationId: null,
  hiddenRelIds: new Set<string>(),
  lockedRelIds: new Set<string>(),
  relationsOnly: false,
  relationDisplayMode: "markers",
  cardsTab: "objects",

  layers: loadLayers(),
  viewerMode: "clean",
  toolMode: "select",
  viewOnlyIssues: false,
  rightView: "cards",

  runId: null,
  runInfo: null,
  eventSource: null,

  toasts: [],

  toast: (text, kind = "info") => {
    const id = toastSeq++;
    set((s) => ({ toasts: [...s.toasts, { id, kind, text }] }));
    window.setTimeout(() => get().dismissToast(id), 6000);
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  loadProject: async () => {
    try {
      const p = await api.getProject();
      set({ project: p, configForm: structuredClone(p.config) });
    } catch (e) {
      get().toast(`加载项目信息失败：${(e as Error).message}`, "error");
    }
  },

  restoreSession: async () => {
    try {
      const ticket = ++sampleSnapshotTicket;
      let r = await api.getSavedPairs();
      if (r.pairs.length === 0 && r.errors.length === 0) r = await api.scanPairs();
      if (ticket !== sampleSnapshotTicket) return;
      set({ samples: r.pairs, pairErrors: r.errors, totalPairs: r.total_pairs, reviewer: get().configForm?.reviewer ?? "" });
      const batches = await api.getReviewBatches();
      set({ reviewBatches: batches.items, activeBatchId: batches.active_batch_id });
      const lastRun = get().project?.last_run_id;
      if (lastRun) {
        try {
          const info = await api.getRun(lastRun);
          if (["queued", "running", "paused"].includes(info.status)) {
            set({runId: lastRun, runInfo: info});
            get().connectRunEvents(lastRun);
          }
        } catch {
          // 历史运行记录缺失不应妨碍打开样本浏览。
        }
      }
      const last = get().configForm?.last_sample_id;
      const chosen = r.pairs.find(p=>p.sample_id===last) ?? r.pairs[0];
      if (chosen) await get().openSample(chosen.sample_id);
    } catch (e) { get().toast(`恢复样本失败：${(e as Error).message}`, "error"); }
  },

  loadDictionary: async () => {
    try {
      const d = await api.getDictionary();
      set({ dictionary: d });
    } catch (e) {
      get().toast(`加载字典失败：${(e as Error).message}`, "error");
    }
  },

  setConfigForm: (patch) =>
    set((s) => ({ configForm: s.configForm ? { ...s.configForm, ...patch } : s.configForm })),

  saveConfig: async () => {
    const cf = get().configForm;
    if (!cf) return;
    set({ savingConfig: true });
    try {
      // 绝不提交 api_key
      await api.saveConfig(cf);
      get().toast("配置已保存", "success");
      await get().loadProject();
    } catch (e) {
      get().toast(`保存配置失败：${(e as Error).message}`, "error");
    } finally {
      set({ savingConfig: false });
    }
  },

  scan: async () => {
    set({ scanning: true });
    try {
      if (get().configForm) await api.saveConfig(get().configForm!);
      const ticket = ++sampleSnapshotTicket;
      const r = await api.scanPairs();
      if (ticket !== sampleSnapshotTicket) return;
      set({ samples: r.pairs, pairErrors: r.errors, totalPairs: r.total_pairs });
      const batch = get().reviewBatches.find(b => b.batch_id === get().activeBatchId);
      if (!get().currentSampleId && r.pairs[0]) await get().openSample(batch?.sample_ids[0] ?? r.pairs[0].sample_id);
      get().toast(`扫描完成：${r.pairs.length} 对，异常 ${r.errors.length} 条`, "success");
    } catch (e) {
      get().toast(`扫描失败：${(e as Error).message}`, "error");
    } finally {
      set({ scanning: false });
    }
  },

  setFilters: (patch) => set((s) => ({ filters: { ...s.filters, ...patch } })),

  toggleSelect: (id, on) =>
    set((s) => {
      const next = new Set(s.selectedIds);
      if (on) next.add(id);
      else next.delete(id);
      return { selectedIds: next };
    }),

  filteredSamples: () => {
    const { samples, filters } = get();
    const kw = filters.search.trim().toLowerCase();
    return samples.filter((p) => {

      if (kw && ![p.sample_id,p.building_name].join(" ").toLowerCase().includes(kw)) return false;
      if (filters.scene && p.scene_id !== filters.scene) return false;
      if (filters.building && p.building_name !== filters.building) return false;
      if (filters.runState && p.run_state !== filters.runState) return false;
      if (filters.needReview && !(p.run_state === "done" || p.run_state === "attention" || p.run_state === "failed")) return false;
      return true;
    });
  },

  selectFiltered: () =>
    set(() => {
      const next = new Set<string>();
      for (const p of get().filteredSamples()) {
        if (p.in_manifest) next.add(p.sample_id);
      }
      return { selectedIds: next };
    }),

  selectAll: () =>
    set((s) => {
      const next = new Set<string>();
      for (const p of s.samples) {
        if (p.in_manifest) next.add(p.sample_id);
      }
      return { selectedIds: next };
    }),

  clearSelection: () => set({ selectedIds: new Set<string>() }),

  openSample: async (id) => {
    const ticket=++openingTicket;
    for(let i=0;get().saving && i<200;i++) await new Promise(resolve=>setTimeout(resolve,25));
    if(ticket!==openingTicket)return;
    const s = get();
    if (s.currentSampleId === id && s.detail) {set({openingSample:false});return;}
    // 未保存修改：自动保存草稿，不丢数据
    if (s.dirty && s.workDoc && s.currentSampleId) {
      try {
        if (!(await s.saveReview(true))) return;
        get().toast("已自动保存上一份的草稿", "info");
      } catch {
        get().toast("自动保存草稿失败，请手动处理", "error");
      }
    }
    if(ticket!==openingTicket)return;
    try {
      set({openingSample:true});
      const detail = await api.getSample(id);
      if(ticket!==openingTicket)return;
      void api.saveConfig({last_sample_id: id});
      const doc = initWorkDoc(id, detail);
      doc.provenance={...doc.provenance,review_pack_id:get().project?.dictionary.version};
      set({
        currentSampleId: id,
        detail,
        workDoc: doc,
        revision: detail.review?.revision ?? 0,
        sampleStatus: detail.review?.sample_review_status ?? "pending",
        statusReason: detail.review?.status_reason ?? "",
        dirty: false,
        pendingChanges: [],
        undoStack: [],
        redoStack: [],
        lastUndoKey: null,
        selectedInstanceId: doc.objects.find(o=>!o.deleted)?.instance_id ?? null,
        showAllBoxes:true,
        toolMode:"select",
        overlapCycle: 0,
        checkedIds: new Set<string>(),
        hiddenIds: new Set<string>(),
        lockedIds: new Set<string>(),
        selectedRelationId: null,
        relationPickTarget:null,
        hiddenRelIds: new Set<string>(),
        lockedRelIds: new Set<string>(),
          relationsOnly: false,
          relationDisplayMode: "markers",
        cardsTab: "objects",
      });
    } catch (e) {
      get().toast(`打开样本失败：${(e as Error).message}`, "error");
    } finally {if(ticket===openingTicket)set({openingSample:false});}
  },

  mutateDoc: (mutator, change, undoKey) => {
    const s = get();
    if (!s.workDoc || s.openingSample) return;
    const pushUndo = !undoKey || undoKey !== s.lastUndoKey;
    const snapshot: UndoEntry = {
      doc: structuredClone(s.workDoc),
      changes: structuredClone(s.pendingChanges),
    };
    const doc = structuredClone(s.workDoc);
    mutator(doc);
    // Any changed instance invalidates the confirmation of relationships depending on it.
    const facts=(o:unknown)=>JSON.stringify(o, (k,v)=>['item_review_status','analysis_role','short_name','reference_note','reference_basis','human_judgment'].includes(k)?undefined:v);
    const altered=new Set(doc.objects.filter(o=>facts(o)!==facts(s.workDoc!.objects.find(x=>x.instance_id===o.instance_id))).map(o=>o.instance_id));
    for(const o of doc.objects) if(altered.has(o.instance_id)) {o.item_review_status='pending';for(const a of o.attributes)a.item_review_status='pending';}
    for(const r of doc.relations) if(!r.deleted && r.roles?.some(role=>role.members.some(m=>altered.has(m.instance_id)))) {
      r.item_review_status='pending';
      delete r.human_judgment;
      if(r.roles.some(role=>role.members.some(m=>doc.objects.find(o=>o.instance_id===m.instance_id)?.deleted))) {r.status='candidate';r.review_reason='参与实例已删除，请替换角色成员或不采用此关系';}
    }
    for(const r of doc.relations){
      const previous=s.workDoc.relations.find(x=>x.relation_instance_id===r.relation_instance_id);
      const newDecision=r.human_judgment?.decision_id&&r.human_judgment.decision_id!==previous?.human_judgment?.decision_id;
      if(!newDecision&&facts(r)!==facts(previous)){delete r.human_judgment;r.item_review_status='pending';}
    }
    projectDocument(doc,s.dictionary);
    if (changesLockedItems(s.workDoc, doc, s.lockedIds, s.lockedRelIds)) {
      get().toast("该对象或关联关系已锁定，请先解锁", "error");
      return;
    }
    const changes = change
      ? [...s.pendingChanges, ...(Array.isArray(change) ? change : [change])]
      : s.pendingChanges;
    set({
      workDoc: doc,
      dirty: true,
      sampleStatus: change && !Array.isArray(change) && change.field === 'object_order'
        ? s.sampleStatus
        : 'pending',
      pendingChanges: changes,
      undoStack: pushUndo ? [...s.undoStack, snapshot] : s.undoStack,
      redoStack: pushUndo ? [] : s.redoStack,
      lastUndoKey: undoKey ?? null,
    });
  },

  undo: () => {
    const s = get();
    if (s.undoStack.length === 0 || !s.workDoc) return;
    const prev = s.undoStack[s.undoStack.length - 1];
    if (changesLockedItems(s.workDoc, prev.doc, s.lockedIds, s.lockedRelIds)) {
      get().toast("撤销会修改已锁定项，请先解锁", "error");
      return;
    }
    set({
      undoStack: s.undoStack.slice(0, -1),
      redoStack: [...s.redoStack, { doc: structuredClone(s.workDoc), changes: structuredClone(s.pendingChanges) }],
      workDoc: prev.doc,
      pendingChanges: prev.changes,
      dirty: true,
      lastUndoKey: null,
    });
  },

  redo: () => {
    const s = get();
    if (s.redoStack.length === 0 || !s.workDoc) return;
    const next = s.redoStack[s.redoStack.length - 1];
    if (changesLockedItems(s.workDoc, next.doc, s.lockedIds, s.lockedRelIds)) {
      get().toast("重做会修改已锁定项，请先解锁", "error");
      return;
    }
    set({
      redoStack: s.redoStack.slice(0, -1),
      undoStack: [...s.undoStack, { doc: structuredClone(s.workDoc), changes: structuredClone(s.pendingChanges) }],
      workDoc: next.doc,
      pendingChanges: next.changes,
      dirty: true,
      lastUndoKey: null,
    });
  },

  setSelectedInstance: (id) =>
    set({ selectedInstanceId: id, overlapCycle: 0, selectedRelationId: null,relationPickTarget:null,cardsTab:'objects' }),
  cycleOverlap: () => set((s) => ({ overlapCycle: s.overlapCycle + 1 })),

  toggleChecked: (id, on) =>
    set((s) => {
      const next = new Set(s.checkedIds);
      if (on) next.add(id);
      else next.delete(id);
      return { checkedIds: next };
    }),

  hideInstance: (id) =>
    set((s) => {
      const next = new Set(s.hiddenIds);
      next.add(id);
      return { hiddenIds: next };
    }),

  isolateInstance: (id) =>
    set((s) => ({
      hiddenIds: new Set(
        (s.workDoc?.objects ?? [])
          .filter((o) => !o.deleted && o.instance_id !== id)
          .map((o) => o.instance_id)
      ),
    })),

  showAllInstances: () => set({ hiddenIds: new Set<string>() }),
  setObjectVisibility: (ids, visible) => set(s => {
    const next = new Set(s.hiddenIds);
    for (const id of ids) visible ? next.delete(id) : next.add(id);
    return { hiddenIds: next };
  }),
  setObjectLocked: (ids, locked) => set(s => {
    const next = new Set(s.lockedIds);
    for (const id of ids) locked ? next.add(id) : next.delete(id);
    return { lockedIds: next };
  }),

  // 2.3：关系选中/隐藏，镜像对象的那套机制；与对象选中互斥
  setSelectedRelation: (id) =>
    set({ selectedRelationId: id, selectedInstanceId: null, overlapCycle: 0,relationPickTarget:null,cardsTab:'relations' }),

  hideRelation: (id) =>
    set((s) => {
      const next = new Set(s.hiddenRelIds);
      next.add(id);
      return { hiddenRelIds: next };
    }),

  isolateRelation: (id) =>
    set((s) => ({
      hiddenRelIds: new Set(
        (s.workDoc?.relations ?? [])
          .filter((r) => !r.deleted && r.relation_instance_id !== id)
          .map((r) => r.relation_instance_id)
      ),
    })),

  showAllRelations: () => set({ hiddenRelIds: new Set<string>() }),
  setRelationVisibility: (ids, visible) => set(s => {
    const next = new Set(s.hiddenRelIds);
    for (const id of ids) visible ? next.delete(id) : next.add(id);
    return { hiddenRelIds: next };
  }),
  setRelationLocked: (ids, locked) => set(s => {
    const next = new Set(s.lockedRelIds);
    for (const id of ids) locked ? next.add(id) : next.delete(id);
    return { lockedRelIds: next };
  }),

  setRelationsOnly: (v) => set({ relationsOnly: v }),
  setRelationDisplayMode: (v) => set({ relationDisplayMode: v }),

  setCardsTab: (t) => set({ cardsTab: t,relationPickTarget:null }),

  setLayer: (key, on) =>
    set((s) => {
      const layers = { ...s.layers, [key]: on };
      localStorage.setItem(LAYER_KEY, JSON.stringify(layers));
      return { layers };
    }),
  allLayersOff: () =>
    set(() => {
      const layers: LayerFlags = { boundary: false, boxes: false, names: false, relations: false, effects: false };
      return { layers };
    }),
  restoreLayers: () => set({ layers: loadLayers() }),
  setViewerMode: (m) => set({ viewerMode: m }),
  setToolMode: (m) => set({ toolMode: m }),
  setViewOnlyIssues: (v) => set({ viewOnlyIssues: v }),
  setRightView: (v) => set({ rightView: v }),

  setReviewer: async (v) => {
    try {
      await api.saveConfig({reviewer:v});
      set(s => ({reviewer:v, configForm:s.configForm ? {...s.configForm,reviewer:v} : null}));
      return true;
    } catch (e) {get().toast(`署名未保存：${(e as Error).message}`,'error'); return false;}
  },
  setSampleStatus: (st) => { const s = get(); if (s.workDoc) set({ sampleStatus: st, dirty: true }); },
  setStatusReason: (v) => { const s = get(); if (s.workDoc) set({ statusReason: v, dirty: true }); },

  saveReview: async (draft, silent = false, secondReview = false) => {
    const s = get();
    if (!s.workDoc || !s.currentSampleId) return false;
    if (s.saving) return false;
    set({ saving: true });
    try {
      const review = await api.putReview(s.currentSampleId, {
        revision: s.revision,
        reviewer: s.reviewer,
        sample_review_status: s.sampleStatus,
        status_reason: s.statusReason,
        draft,
        items: s.workDoc,
        changes: s.pendingChanges,
        source_version_id: s.detail?.review?.source_version_id ?? s.detail?.latest_response?.version_id,
        review_action:secondReview?"second_review":undefined,
        review_mode:"compact-v4",
        review_pack_id:s.project?.dictionary.version,
      });
      // Successful writes invalidate older list reads before updating visible counts.
      ++sampleSnapshotTicket;
      set(state => ({samples: state.samples.map(p => p.sample_id === s.currentSampleId
        ? {...p, review_stage: review.review_stage} : p)}));
      void get().scanQuiet();
      const changedDuringSave = get().workDoc !== s.workDoc || get().sampleStatus !== s.sampleStatus || get().statusReason !== s.statusReason;
      if (changedDuringSave) {
        set({revision: review.revision, detail: s.detail ? {...s.detail, review} : s.detail});
        if (!silent) get().toast("已保存前一刻的记录；后续修改仍待保存", "info");
        return true;
      }
      set({
        revision: review.revision,
        ...(secondReview?{workDoc:review.items}:{}),
        dirty: false,
        pendingChanges: [],
        undoStack: draft ? get().undoStack : [],
        redoStack: draft ? get().redoStack : [],
        detail: s.detail ? { ...s.detail, review, run_state: !review.draft && ["confirmed", "modified_confirmed"].includes(review.sample_review_status) ? "reviewed" : "done" } : s.detail,
      });
      if (!silent) get().toast(draft ? "草稿已保存" : "复核已保存", "success");
      return true;
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 409) {
        get().toast("版本冲突，请刷新后重试", "error");
        // Preserve local unsaved edits on conflict; never silently reload.

      } else if (err.status === 422) {
        get().toast("当前内容未满足提交条件，修改仍保留，可存草稿", "error");
      } else {
        get().toast(`保存失败：${err.message}`, "error");
      }
      return false;
    } finally {
      set({ saving: false });
    }
  },

  applyBatchStatus: async (status) => {
    const s = get();
    if ([...s.checkedIds].some(id => s.lockedIds.has(id))) {
      get().toast("勾选项中有已锁定对象，请先解锁或取消勾选", "error");
      return;
    }
    if (!s.currentSampleId || s.checkedIds.size === 0) {
      get().toast("请先在右栏勾选要明确的对象集合", "error");
      return;
    }
    try {
      s.mutateDoc((doc) => {
        for (const o of doc.objects) if (s.checkedIds.has(o.instance_id)) {o.item_review_status = status; for(const a of o.attributes) a.item_review_status=status;}
      }, {op: "status", target: [...s.checkedIds].join(","), field: "item_review_status", before: "pending", after: status, reason: "人工批量确认"});
      const count = s.checkedIds.size;
      if (!(await get().saveReview(true))) return;
      set({checkedIds: new Set<string>()});
      get().toast(`已批量更新 ${count} 项`, "success");
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 409) get().toast("版本冲突，请刷新后重试", "error");
      else get().toast(`批量更新失败：${err.message}`, "error");
    }
  },

  startRun: async () => {
    const s = get();
    if (!s.project?.credentials.configured) {
      get().toast("未配置API Key，不会发起请求", "error");
      return;
    }
    const ids = [...s.selectedIds];
    if (ids.length === 0) {
      get().toast("请先勾选要识别的样本", "error");
      return;
    }
    try {
      const project=await api.getProject(),cfg=project.config;
      set({project,configForm:{...cfg}});
      if(cfg.model!=='qwen3.7-plus'){get().toast('当前仅授权 qwen3.7-plus，请先修改并保存模型设置','error');return;}
      const ok=window.confirm(`调用模型：${cfg.model}\n已选 ${ids.length} 个，本轮基础调用上限 ${cfg.max_requests_per_run ?? 10} 次，${cfg.pipeline_mode === 'two_step'?'两步模式每样本最多2次':'一次完成要素、属性与关系，每样本1次'}；已有相同结果会跳过。\n确认按上述模型开始？`);
      if(!ok)return;
      const r = await api.createRun(ids,'',cfg.model);
      set({ runId: r.run_id });
      get().toast(`已创建运行 ${r.run_id}，排队 ${r.queued} 个`, "success");
      if (r.skipped.length > 0) {
        get().toast(`跳过 ${r.skipped.length} 个（含缓存命中不重复收费）`, "info");
      }
      get().connectRunEvents(r.run_id);
      void get().refreshRun();
    } catch (e) {
      get().toast(`创建运行失败：${(e as Error).message}`, "error");
    }
  },

  connectRunEvents: (runId) => {
    get().disconnectRunEvents();
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`);
    const onEvent = () => {
      void get().refreshRun();
      // 同步刷新样本列表状态
      void get().scanQuiet();
      const s = get();
      if (s.currentSampleId && !s.dirty) {
        const id = s.currentSampleId;
        void api.getSample(id).then(detail => {
          if (get().currentSampleId === id && !get().dirty) set({detail, workDoc: initWorkDoc(id, detail)});
        }).catch(() => {});
      }
    };
    es.addEventListener("item_start", onEvent);
    es.addEventListener("item_stage", onEvent);
    es.addEventListener("item_done", onEvent);
    es.addEventListener("item_failed", onEvent);
    es.addEventListener("run_done", onEvent);
    es.addEventListener("run_paused", onEvent);
    es.addEventListener("run_cancelled", onEvent);
    es.onerror = () => {
      /* EventSource 自动重连 */
    };
    set({ eventSource: es });
  },

  disconnectRunEvents: () => {
    const es = get().eventSource;
    if (es) es.close();
    set({ eventSource: null });
  },

  runAction: async (action) => {
    const s = get();
    if (!s.runId) return;
    try {
      await api.runAction(s.runId, action);
      if (action === "resume") get().connectRunEvents(s.runId);
      await get().refreshRun();
    } catch (e) {
      get().toast(`操作失败：${(e as Error).message}`, "error");
    }
  },

  refreshRun: async () => {
    const s = get();
    if (!s.runId) return;
    try {
      const info = await api.getRun(s.runId);
      if (get().runId !== s.runId) return;
      const before = get().runInfo;
      set({ runInfo: info });
      const changed = before?.status !== info.status ||
        before?.items.some((item, i) => item.status !== info.items[i]?.status || item.version_id !== info.items[i]?.version_id || item.stage !== info.items[i]?.stage);
      if (changed) {
        void get().scanQuiet();
        const now = get();
        if (now.currentSampleId && !now.dirty) {
          const id = now.currentSampleId;
          void api.getSample(id).then(detail => {
            if (get().currentSampleId === id && !get().dirty) set({ detail, workDoc: initWorkDoc(id, detail) });
          }).catch(() => {});
        }
      }
      if (["done", "failed", "cancelled"].includes(info.status)) get().disconnectRunEvents();
    } catch {
      /* 忽略刷新失败 */
    }
  },
  dismissRunPanel: () => {
    get().disconnectRunEvents();
    set({ runId: null, runInfo: null });
  },

  // 内部：不弹 toast 的扫描状态刷新
  scanQuiet: async () => {
    try {
      const ticket = ++sampleSnapshotTicket;
      const r = await api.getSavedPairs();
      if (ticket !== sampleSnapshotTicket) return;
      set({ samples: r.pairs, pairErrors: r.errors, totalPairs: r.total_pairs });
    } catch {
      /* 忽略 */
    }
  },
}));
