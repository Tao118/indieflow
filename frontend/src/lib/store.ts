import { create } from 'zustand';
import type {
  RulesState,
  Stage,
  StageOutputs,
  StageStatus,
  UIState,
  WorkflowState,
} from '@/types';

// ===== 工作流状态切片 =====
interface WorkflowSlice extends WorkflowState {
  setWorkflow: (payload: Partial<WorkflowState>) => void;
  updateOutput: <K extends keyof StageOutputs>(
    stage: K,
    output: StageOutputs[K],
  ) => void;
  setStage: (stage: Stage | null, status?: StageStatus | null) => void;
  setRejectionFeedback: (feedback: string | null) => void;
  pushHistory: (entry: WorkflowState['history'][number]) => void;
  reset: () => void;
}

const initialWorkflow: WorkflowState = {
  workflowId: null,
  currentStage: null,
  stageStatus: null,
  outputs: {},
  rejectionFeedback: null,
  history: [],
};

// ===== 规则状态切片 =====
interface RulesSlice extends RulesState {
  setRules: (rules: Partial<RulesState>) => void;
  updateRule: <K extends keyof RulesState>(key: K, value: RulesState[K]) => void;
}

const initialRules: RulesState = {
  publishTimes: [],
  dailyLimit: 3,
  autoReplyKeywords: [],
  priceFloor: 0,
  revisionLimit: 2,
};

// ===== UI 状态切片 =====
interface UISlice extends UIState {
  toggleSidebar: () => void;
  setSidebarOpen: (open: boolean) => void;
  setActivePage: (page: string) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
}

const initialUI: UIState = {
  sidebarOpen: false,
  activePage: 'dashboard',
  loading: false,
  error: null,
};

// ===== 组合 Store =====
export type AppStore = WorkflowSlice & RulesSlice & UISlice;

export const useAppStore = create<AppStore>((set) => ({
  // ----- 工作流 -----
  ...initialWorkflow,
  setWorkflow: (payload) =>
    set((state) => ({ ...state, ...payload })),
  updateOutput: (stage, output) =>
    set((state) => ({
      outputs: { ...state.outputs, [stage]: output },
    })),
  setStage: (stage, status = null) =>
    set({ currentStage: stage, stageStatus: status }),
  setRejectionFeedback: (feedback) => set({ rejectionFeedback: feedback }),
  pushHistory: (entry) =>
    set((state) => ({ history: [...state.history, entry] })),
  reset: () => set({ ...initialWorkflow }),

  // ----- 规则 -----
  ...initialRules,
  setRules: (rules) => set((state) => ({ ...state, ...rules })),
  updateRule: (key, value) =>
    set({ [key]: value } as unknown as Partial<AppStore>),

  // ----- UI -----
  ...initialUI,
  toggleSidebar: () =>
    set((state) => ({ sidebarOpen: !state.sidebarOpen })),
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  setActivePage: (page) => set({ activePage: page }),
  setLoading: (loading) => set({ loading }),
  setError: (error) => set({ error }),
}));

// ===== 向后兼容的旧 store 导出（保留 useWorkflowStore 名称） =====
export const useWorkflowStore = useAppStore;

// 默认导出方便使用
export default useAppStore;
