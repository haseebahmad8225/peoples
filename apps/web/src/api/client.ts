const API_BASE = import.meta.env.VITE_API_URL || '/api/v1'

export interface UserSummary {
  id: string
  person_id: string
  email: string
  system_role: 'admin' | 'hr' | 'manager' | 'employee' | 'candidate'
  first_name: string
  last_name: string
  lifecycle_stage: string
  permissions: string[]
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  user: UserSummary
}

export interface PersonSkill {
  id: string
  skill_id: string
  skill_name: string
  category: string
  proficiency_level: number
  source: string
}

export interface Person {
  id: string
  lifecycle_stage: string
  status: string
  first_name: string
  last_name: string
  full_name: string
  work_email: string | null
  role_id: string | null
  role_title: string | null
  department_id: string | null
  department_name: string | null
  team_id: string | null
  team_name: string | null
  manager_id: string | null
  manager_name: string | null
  hire_date: string | null
  termination_date: string | null
  anonymized_at: string | null
  can_view_sensitive: boolean
  sensitive: Record<string, unknown> | null
  skills: PersonSkill[]
}

export interface PaginatedPeople {
  items: Person[]
  total: number
  page: number
  page_size: number
}

export interface Team {
  id: string
  department_id: string
  department_name: string | null
  name: string
  manager_person_id: string | null
  manager_name: string | null
  headcount: number
  privacy_eligible: boolean
}

export interface Department {
  id: string
  name: string
  code: string
  parent_department_id: string | null
  head_person_id: string | null
}

export interface OrgTreeNode {
  id: string
  full_name: string
  work_email: string | null
  role_title: string | null
  department_name: string | null
  team_name: string | null
  manager_id: string | null
  reports: OrgTreeNode[]
}

export interface DocumentItem {
  id: string
  owner_person_id: string | null
  category: string
  title: string
  mime_type: string
  size_bytes: number
  sha256_checksum: string
  is_encrypted: boolean
  retention_until: string | null
  created_at: string
}

export interface AuditLogItem {
  id: number
  occurred_at: string
  actor_user_id: string | null
  actor_role: string
  action: string
  resource_type: string
  resource_id: string
  target_person_id: string | null
  ip_address: string | null
  request_id: string | null
  diff_redacted: Record<string, unknown>
  prev_hash: string
  entry_hash: string
}

export interface PaginatedAuditLogs {
  items: AuditLogItem[]
  total: number
  page: number
  page_size: number
}

export interface RetentionPolicy {
  id: string
  entity_type: string
  lifecycle_stage: string
  retention_days: number
  action: string
  is_active: boolean
  updated_at: string
}

export interface PrivacyRequestItem {
  id: string
  person_id: string
  person_name: string | null
  request_type: 'export' | 'delete'
  status: string
  requested_by_user_id: string
  approved_by_user_id: string | null
  export_document_id: string | null
  notes: string | null
  created_at: string
  completed_at: string | null
}

// --- Phase 3: Onboarding & Admin ---
export interface RoleItem {
  id: string
  title: string
  level: string
  department_id: string
  comp_band_min: number | null
  comp_band_max: number | null
}

export interface OfferItem {
  id: string
  application_id: string | null
  person_id: string
  person_name: string
  person_stage: string
  role_id: string
  role_title: string
  department_id: string
  department_name: string
  team_id: string | null
  team_name: string | null
  manager_id: string | null
  manager_name: string | null
  compensation: {
    currency?: string
    base_salary?: number
    bonus_target_pct?: number
    equity_shares?: number
  } | null
  start_date: string
  offer_letter_document_id: string | null
  offer_letter_sha256: string | null
  offer_letter_preview: string | null
  status: string
  sent_at: string | null
  expires_at: string | null
  signed_at: string | null
  confirmed_at: string | null
  signature_payload: {
    typed_full_name?: string
    signed_at?: string
    signer_ip?: string
    document_sha256?: string
  } | null
  decline_reason: string | null
  created_at: string
}

export interface ChecklistTemplateItem {
  id: string
  title: string
  description: string | null
  assignee_role: string
  due_offset_days: number
  required_document_category: string | null
  sort_order: number
}

export interface ChecklistTemplate {
  id: string
  name: string
  role_id: string | null
  department_id: string | null
  is_default: boolean
  items: ChecklistTemplateItem[]
  created_at: string
}

export interface OnboardingTask {
  id: string
  person_id: string
  person_name: string
  offer_id: string | null
  title: string
  description: string | null
  assigned_to_person_id: string | null
  assignee_role: string
  required_document_category: string | null
  due_date: string | null
  status: string
  linked_document_id: string | null
  linked_document_title: string | null
  completed_at: string | null
}

export interface OnboardingTasksResponse {
  items: OnboardingTask[]
  total: number
  completed: number
  progress_pct: number
}

export interface ComplianceItemDef {
  id: string
  code: string
  title: string
  item_type: string
  policy_document_id: string | null
  policy_document_title: string | null
  valid_for_days: number | null
  required_for_roles: string[]
  is_mandatory: boolean
}

export interface ComplianceRecordItem {
  id: string
  person_id: string
  person_name: string
  compliance_item_id: string
  item_code: string
  item_title: string
  item_type: string
  policy_document_id: string | null
  policy_document_title: string | null
  status: string
  acknowledged_at: string | null
  issued_at: string | null
  expires_at: string | null
  days_until_expiry: number | null
  evidence_document_id: string | null
  evidence_document_title: string | null
}

export interface PolicyCitation {
  document_id: string
  title: string
  chunk_index: number
  excerpt: string
}

export interface PolicyQAMessage {
  id: string
  question: string
  answer: string
  citations: PolicyCitation[]
  confidence: number
  grounded_only: boolean
  llm_provider: string
  llm_model: string
  disclaimer: string
  created_at: string
}

// --- Phase 4: Performance ---
export interface KeyResultItem {
  id: string
  title: string
  target: number
  current: number
  unit: string
}

export interface GoalItem {
  id: string
  owner_person_id: string
  owner_name: string
  team_id: string | null
  team_name: string | null
  parent_goal_id: string | null
  cycle_id: string | null
  title: string
  description: string | null
  key_results: KeyResultItem[]
  progress_pct: number
  status: string
  due_date: string | null
  updated_at: string
}

export interface FeedbackItem {
  id: string
  from_person_id: string
  from_person_name: string
  to_person_id: string
  to_person_name: string
  visibility: 'private_to_manager' | 'shared_with_recipient' | 'public_team'
  category: 'praise' | 'constructive' | 'coaching'
  content: string
  linked_goal_id: string | null
  linked_goal_title: string | null
  created_at: string
}

export interface OneOnOneItem {
  id: string
  manager_person_id: string
  manager_name: string
  report_person_id: string
  report_name: string
  meeting_date: string
  agenda_items: string[]
  shared_notes: string | null
  can_view_private_notes: boolean
  manager_private_notes: string | null
  action_items: { id: string; text: string; done: boolean }[]
  updated_at: string
}

export interface ReviewCycleItem {
  id: string
  name: string
  period_start: string
  period_end: string
  self_review_due: string
  manager_review_due: string
  status: string
  reviews_count: number
  created_at: string
}

export interface PerformanceReviewItem {
  id: string
  cycle_id: string
  cycle_name: string
  subject_person_id: string
  subject_name: string
  manager_person_id: string
  manager_name: string
  status: string
  self_assessment: string | null
  ai_draft_summary: string | null
  ai_draft_reasoning: {
    reasoning?: string
    confidence?: number
    provider?: string
    model?: string
    inputs_used?: Record<string, unknown>
    protected_attributes_used?: boolean
    requires_human_edit_and_approval?: boolean
  } | null
  ai_draft_generated_at: string | null
  manager_final_summary: string | null
  manager_edited_from_draft: boolean
  rating: number | null
  promotion_recommended: boolean
  approved_at: string | null
  shared_at: string | null
  employee_acknowledged_at: string | null
  updated_at: string
}

// --- Phase 5: Hiring & ATS ---
export interface JobPostingItem {
  id: string
  role_id: string
  role_title: string
  department_id: string
  department_name: string
  hiring_manager_id: string
  hiring_manager_name: string
  title: string
  description: string
  required_skills: string[]
  location: string
  employment_type: string
  salary_band_min: number | null
  salary_band_max: number | null
  status: string
  applications_count: number
  can_view_pipeline?: boolean
  published_at: string | null
  created_at: string
}

export interface ApplicationItem {
  id: string
  job_posting_id: string
  job_title: string
  candidate_person_id: string
  candidate_name: string
  candidate_stage: string
  resume_document_id: string | null
  stage: string
  stage_order: number
  anonymized_resume_text: string | null
  anonymization_report: {
    redactions?: Record<string, number>
    total_redactions?: number
    pii_stripped_before_llm?: boolean
  } | null
  ai_match_score: number | null
  ai_match_explanation: string | null
  ai_match_rubric: {
    matched_skills?: string[]
    missing_skills?: string[]
    confidence?: number
    provider?: string
    model?: string
    protected_attributes_used?: boolean
    requires_human_decision?: boolean
  } | null
  decision_reason: string | null
  decision_at: string | null
  interviews_count: number
  scorecards_count: number
  created_at: string
  updated_at: string
}

export interface KanbanPipelineResponse {
  job: JobPostingItem
  columns: Record<string, ApplicationItem[]>
}

export interface InterviewItem {
  id: string
  application_id: string
  stage_name: string
  scheduled_start: string
  scheduled_end: string
  location_or_link: string
  interviewer_person_ids: string[]
  interviewer_names: string[]
  status: string
  scorecards_submitted: number
}

export interface ScorecardItem {
  id: string
  interview_schedule_id: string
  application_id: string
  interviewer_person_id: string
  interviewer_name: string
  rubric_scores: { criterion: string; score: number; notes?: string }[]
  overall_rating: number
  recommendation: string
  strengths: string
  concerns: string | null
  submitted_at: string
}

export interface ScorecardsListResponse {
  blind_mode_locked: boolean
  blind_mode_message: string | null
  items: ScorecardItem[]
}

// --- Phase 6: Retention Analytics ---
export interface PulseQuestion {
  id: string
  text: string
  scale: number
}

export interface PulseSurveyItem {
  id: string
  title: string
  description: string | null
  questions: PulseQuestion[]
  status: string
  opens_at: string
  closes_at: string | null
  is_anonymous: boolean
  min_group_size: number
  total_responses: number
  caller_has_responded: boolean
}

export interface TeamPulseResult {
  team_id: string
  team_name: string
  response_count: number
  suppressed: boolean
  suppression_reason: string | null
  avg_sentiment: number | null
  question_averages: Record<string, number>
}

export interface PulseSurveyResults {
  survey_id: string
  title: string
  min_group_size: number
  total_responses: number
  teams: TeamPulseResult[]
}

export interface StayExitInterviewItem {
  id: string
  person_id: string
  person_name: string
  interview_type: 'stay' | 'exit'
  interviewer_person_id: string
  interviewer_name: string
  conducted_at: string
  primary_drivers: string[]
  structured_notes: string | null
  themes: string[]
  attrition_reason_category: string | null
  created_at: string
}

export interface InterviewThemes {
  suppressed: boolean
  suppression_reason: string | null
  interview_count: number
  top_themes: { theme: string; count: number }[]
}

export interface TeamAttritionCard {
  team_id: string
  team_name: string
  department_name: string | null
  headcount: number
  suppressed: boolean
  suppression_reason: string | null
  risk_score: number | null
  risk_band: 'low' | 'moderate' | 'elevated' | 'suppressed_privacy'
  contributing_factors: {
    signal: string
    impact: string
    direction: string
    summary: string
  }[]
  ai_narrative_insight: string | null
  protected_attributes_used: boolean
  snapshot_date: string | null
}

export interface AttritionDashboard {
  min_group_size: number
  protected_attributes_used: boolean
  eligible_teams_count: number
  suppressed_teams_count: number
  teams: TeamAttritionCard[]
}

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export function getStoredTokens() {
  return {
    access: localStorage.getItem('peopleos_access_token'),
    refresh: localStorage.getItem('peopleos_refresh_token'),
  }
}

export function setStoredTokens(access: string, refresh: string) {
  localStorage.setItem('peopleos_access_token', access)
  localStorage.setItem('peopleos_refresh_token', refresh)
}

export function clearStoredTokens() {
  localStorage.removeItem('peopleos_access_token')
  localStorage.removeItem('peopleos_refresh_token')
}

async function parseError(res: Response): Promise<ApiError> {
  try {
    const body = await res.json()
    if (body?.error) {
      return new ApiError(res.status, body.error.code || 'API_ERROR', body.error.message || res.statusText)
    }
    if (body?.detail) {
      return new ApiError(res.status, 'API_ERROR', typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
    }
  } catch {
    // ignore JSON parse failure
  }
  return new ApiError(res.status, 'HTTP_ERROR', res.statusText || 'Request failed')
}

export async function apiFetch<T>(path: string, init: RequestInit = {}, retryOn401 = true): Promise<T> {
  const { access, refresh } = getStoredTokens()
  const headers = new Headers(init.headers)
  if (access && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${access}`)
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers })

  if (res.status === 401 && retryOn401 && refresh && !path.startsWith('/auth/')) {
    const refreshRes = await fetch(`${API_BASE}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    })
    if (refreshRes.ok) {
      const refreshed: TokenResponse = await refreshRes.json()
      setStoredTokens(refreshed.access_token, refreshed.refresh_token)
      return apiFetch<T>(path, init, false)
    }
    clearStoredTokens()
  }

  if (!res.ok) {
    throw await parseError(res)
  }

  if (res.status === 204) {
    return undefined as T
  }
  return res.json()
}

export async function apiDownload(path: string, filename: string): Promise<void> {
  const { access } = getStoredTokens()
  const res = await fetch(`${API_BASE}${path}`, {
    headers: access ? { Authorization: `Bearer ${access}` } : {},
  })
  if (!res.ok) {
    throw await parseError(res)
  }
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
