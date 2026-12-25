export type Dict = Record<string, any>;

export interface UserProfile {
  user_id: string;
  username?: string;
  display_name?: string;
  identity_type?: string;
  math_type?: string;
  eng_type?: string;
  major_code?: string;
  is_cross_exam?: number | boolean;
  target_date?: string;
  daily_minutes?: number;
  exam_cycle?: number;
  nickname?: string;
  [key: string]: any;
}

export interface TaskItem {
  id: string;
  slot_type: "deep" | "fragment" | string;
  period_label: string;
  subject: string;
  title: string;
  node_id?: string | null;
  est_minutes: number;
  status: string;
  priority_tier: string;
  done?: boolean;
}

export interface HabitItem {
  id: string;
  subject: string;
  title: string;
  target_per_day: number;
  completed: boolean;
  checkin_date?: string | null;
}

export interface DashboardData {
  user_id: string;
  profile: UserProfile;
  today: string;
  days_to_exam: number | null;
  metrics: {
    days_to_exam: number | null;
    today_total_score: number | null;
    open_errors: number;
    due_vocab: number;
    open_gaps: number;
  };
  tasks: TaskItem[];
  habits: HabitItem[];
  pomodoro_today: { count: number; actual_minutes: number; planned_minutes: number };
  today_review: Dict | null;
  recent_reviews: Dict[];
  growth_curve: Dict[];
  target_schools: Dict[];
  active_stage: Dict | null;
  next_milestone: Dict | null;
}

export interface StreamEvent {
  type: string;
  data: Dict;
  run_id?: string;
  seq?: number;
  ts?: string;
}

export interface RoleOption {
  id: string;
  label: string;
}

export interface BooklistSubject {
  textbook: string;
  workbook: string;
}

export type Booklist = Record<"math" | "english" | "politics" | "major", BooklistSubject>;

export interface Thresholds {
  daily_score_weights?: Record<string, number>;
  stage_gate_hint_score?: number;
  math_stoploss_minutes?: Record<string, number>;
  english_reading_pace_minutes?: number;
  ukb_evolution?: Record<string, number>;
  fake_effort_hints?: Record<string, number>;
  [key: string]: any;
}

export interface ProfileData extends UserProfile {
  identity_type: string;
  math_type: string;
  eng_type: string;
  major_code: string;
  is_cross_exam: number | boolean;
  target_date: string;
  daily_minutes: number;
  exam_cycle: number;
  nickname: string;
  anxiety_level: number;
  undergrad_school?: string;
  undergrad_major?: string;
  cet4_score?: number | null;
  cet6_score?: number | null;
  golden_hours?: string;
  explanation_level?: string;
  scenario_mode?: string;
  major_mode?: string;
  booklist?: Booklist;
  account_mode?: string;
  target_schools?: Record<string, any>[];
  thresholds?: Thresholds;
}

export interface KbEntrySummary {
  entry_id: string;
  scope: string;
  found_in?: string;
  type_id: string;
  status: string;
  title: string;
  category: string;
  summary: string;
  domains: string[];
  topics: string[];
  tags: { facet: string; slug: string }[];
  sources: Record<string, any>[];
  conditions: Record<string, any>[];
  exam_cycle?: number | null;
  char_count: number;
  rev_no?: number;
  mechanism_anchor?: string;
  maturity_tier?: string;
  updated_at?: string;
  created_at?: string;
  [key: string]: any;
}

export interface KbEntryDetail {
  entry_id: string;
  type_id: string;
  status: string;
  title: string;
  category: string;
  fields: Record<string, any>;
  tags: { facet: string; slug: string }[];
  conditions: Record<string, any>[];
  sources: Record<string, any>[];
  status_note?: string;
  char_count?: number;
  rev_no?: number;
  author?: string;
  change_note?: string;
  created_at?: string;
  updated_at?: string;
  scope?: string;
  found_in?: string;
  exam_cycle?: number | null;
  blind_preset?: string;
  excluded_categories?: string[];
  attachments?: Record<string, any>[];
  doc_attachments?: Record<string, any>[];
  relations?: Record<string, any>[];
  revision_history?: Record<string, any>[];
  [key: string]: any;
}

export interface KbEntryListResponse {
  ok: boolean;
  entries: KbEntrySummary[];
  items?: KbEntrySummary[];
  total: number;
  blind_preset: string;
  excluded_categories: string[];
  filters?: Record<string, any>;
}

export interface KbScopeStats {
  total: number;
  status_counts: Record<string, number>;
  categories: Record<string, number>;
  intake_pending: number;
  pillars?: Record<string, number>;
  gaps?: { open: number; resolved: number };
  bridges?: { active: number; candidate: number };
  [key: string]: any;
}

export interface KbOverview {
  user_id?: string;
  exam_cycle?: number;
  public: KbScopeStats;
  personal: KbScopeStats;
  categories: Record<string, number>;
  pillars: Record<string, number>;
  gaps: { open: number; resolved: number };
  bridges: { active: number; candidate: number };
  intake: { public: number; personal: number; total: number; pending: number };
  intake_pending?: number;
  [key: string]: any;
}

export interface KbGap {
  gap_id: string;
  topic_slug: string;
  domain: string;
  gap_kind: string;
  title: string;
  goal: string;
  tried_and_observed?: string[];
  missing_mechanism: string;
  mechanism_anchor?: string;
  hit_count: number;
  status: string;
  resolved_by_entry_id?: string | null;
  resolution_note?: string;
  created_at?: string;
  updated_at?: string;
}

export interface KbTopicState {
  entry_id: string;
  topic_slug: string;
  domain: string;
  pillar: string;
  mechanism_anchor?: string;
  title: string;
  status: string;
  type_id?: string;
  verified_tasks_count: number;
  helped_count?: number;
  boundary_miss_count?: number;
  needs_boundary_split?: boolean;
  updated_at?: string;
}

export interface KbBridge {
  bridge_id: string;
  substrate: string;
  mechanism_anchor: string;
  title: string;
  abstract_principle: string;
  invariant_or_recipe: string;
  disqualifier: string;
  status: string;
  domains: string[];
  role_slots?: Record<string, any>;
  bindings?: Record<string, any>[];
  updated_at?: string;
}

export interface KbLivingGraph {
  ok: boolean;
  user_id?: string;
  topic_states: KbTopicState[];
  pillars: Record<string, number>;
  gaps: {
    open: KbGap[];
    resolved: KbGap[];
    open_count: number;
    resolved_count: number;
  };
  open_gaps?: KbGap[];
  resolved_gaps?: KbGap[];
  bridges: KbBridge[];
  bridge_counts: { active: number; candidate: number };
}

export interface KbValidationResult {
  ok: boolean;
  entry_id: string;
  status: string;
  action: string;
  verified_rounds: number;
  required_rounds: number;
  promoted: boolean;
  round_ref?: string;
  outcome?: string;
  provenance?: string;
}

export interface ContextPreview {
  ok: boolean;
  agent_role: string;
  subject_domain: string;
  query: string;
  blind_preset: string;
  context_hash: string;
  total_chars: number;
  excluded_categories: string[];
  slot1_hard_constraints: Record<string, any>;
  slot2_target_knowledge: Record<string, any>;
  slot3_student_twin: Record<string, any>;
  slot4_drilldown_index: Record<string, any>;
  slots?: Record<string, any>;
  slots_summary?: Record<string, any>;
  generated_at?: string;
  [key: string]: any;
}

export interface AgentRoleSlot {
  slot_index: number;
  slot_id: string;
  role_id: string;
  label: string;
  status: string;
  runtime: string;
}

export interface SafetyGuardrail {
  rule_id: string;
  label: string;
  status: string;
  scope: string;
}

export interface AdminOverview {
  ok: boolean;
  public_intake_queue: Record<string, any>[];
  intake_queue?: Record<string, any>[];
  intake_pending_count: number;
  intake_state_counts: Record<string, number>;
  recent_intake?: Record<string, any>[];
  agent_role_slots: AgentRoleSlot[];
  role_slots?: AgentRoleSlot[];
  role_count: number;
  safety_guardrails: SafetyGuardrail[];
  guardrails?: SafetyGuardrail[];
  blind_presets: { id: string; label: string; exclude_categories: string[]; include_trial?: boolean }[];
  recent_agent_runs: Record<string, any>[];
  agent_runs?: Record<string, any>[];
  [key: string]: any;
}

export interface PoliticsBankChapter {
  no: number;
  title: string;
  subject: string;
  count: number;
}

export interface PoliticsBankKnowledge {
  no: number;
  title: string;
}

export interface PoliticsBankQuestion {
  id: number;
  type: "单选" | "多选" | string;
  subject: string;
  chapterNo: number;
  chapter: string;
  knowledge: PoliticsBankKnowledge[];
  kpDirection?: string;
  kpPrefix?: string;
  source?: string;
  isMock?: boolean;
  stem: string;
  options: Record<string, string>;
  optionLabels: string[];
  explanationTags: string[];
}

export interface PoliticsBankRecord {
  selected: string;
  correct: boolean;
  ts: number;
}

export interface PoliticsBankWrongEntry {
  count: number;
  lastAt: number;
  mastered: boolean;
}

export interface PoliticsBankPrefs {
  chapter: "all" | number;
  type: "all" | "单选" | "多选";
  status: "all" | "unanswered" | "wrong" | "fav";
  wrongShowAll: boolean;
  autoNext: boolean;
  currentId: number | null;
}

export interface PoliticsBankRevealed {
  answer: string;
  explanation: string[];
  explanationTags: string[];
}

export interface PoliticsBankStats {
  total: number;
  done: number;
  correct: number;
  accuracy: number;
  wrong_unmastered: number;
  wrong_total: number;
  favorites: number;
}

export interface PoliticsBankPayload {
  ok: boolean;
  bank_id: string;
  title: string;
  source_note: string;
  total_questions: number;
  chapters: PoliticsBankChapter[];
  questions: PoliticsBankQuestion[];
  revealed: Record<string, PoliticsBankRevealed>;
  state: {
    records: Record<string, PoliticsBankRecord>;
    wrongBook: Record<string, PoliticsBankWrongEntry>;
    favorites: Record<string, boolean>;
    prefs: PoliticsBankPrefs;
  };
  stats: PoliticsBankStats;
}

export interface PoliticsAnalyticsBucket {
  total: number;
  done: number;
  correct: number;
  wrong_unique: number;
  wrong_unmastered: number;
  wrong_hits: number;
  accuracy: number;
  error_rate: number;
}

export interface PoliticsAnalyticsTypeRow extends PoliticsAnalyticsBucket {
  type: string;
}

export interface PoliticsAnalyticsSubjectRow extends PoliticsAnalyticsBucket {
  subject: string;
}

export interface PoliticsAnalyticsChapterRow extends PoliticsAnalyticsBucket {
  no: number;
  subject: string;
  title: string;
}

export interface PoliticsAnalyticsKnowledgeRow {
  kp_no: number;
  title: string;
  subject: string;
  chapter_no: number;
  chapter: string;
  wrong_unique: number;
  wrong_unmastered: number;
  wrong_hits: number;
}

export interface PoliticsAnalyticsWrongItem {
  id: number;
  type: string;
  subject: string;
  chapterNo: number;
  chapter: string;
  stem: string;
  knowledge: PoliticsBankKnowledge[];
  wrong_count: number;
  mastered: boolean;
  last_at: number;
  last_selected: string;
}

export interface PoliticsAnalyticsTrendPoint {
  iso_date: string;
  date: string;
  done: number;
  correct: number;
  wrong: number;
  accuracy: number;
}

export interface PoliticsAnalyticsPayload {
  ok: boolean;
  bank_id: string;
  title: string;
  summary: {
    total_questions: number;
    done: number;
    correct: number;
    accuracy: number;
    wrong_unique: number;
    wrong_unmastered: number;
    wrong_mastered: number;
    wrong_hits_total: number;
    mastery_rate: number;
    favorites: number;
  };
  by_type: PoliticsAnalyticsTypeRow[];
  by_subject: PoliticsAnalyticsSubjectRow[];
  by_chapter: PoliticsAnalyticsChapterRow[];
  weakest_chapters: PoliticsAnalyticsChapterRow[];
  by_knowledge: PoliticsAnalyticsKnowledgeRow[];
  top_wrong_questions: PoliticsAnalyticsWrongItem[];
  daily_trend: PoliticsAnalyticsTrendPoint[];
  error_cause_breakdown: {
    total_count: number;
    active_count: number;
    graduated_count: number;
    track_counts: { A: number; B: number; other: number };
    top_causes: { cause: string; count: number }[];
  };
}
