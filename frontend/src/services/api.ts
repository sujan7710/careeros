import type {
  AssistantApprovalItem,
  AssistantConversationDetail,
  AssistantConversationSummary,
  AssistantSendResponse,
  CandidateProfile,
  CareerDashboardData,
  CandidateProfileUpdatePayload,
  DashboardSummary,
  EligibilityEvaluation,
  FieldVerificationStatus,
  GeographicScope,
  GovernmentNoticeDetail,
  GovernmentNoticeSummary,
  HealthResponse,
  OpportunityCategory,
  OpportunityStatus,
  OpportunitySummary,
  OpportunityType,
  PaginatedResponse,
  PayStatus,
  PipelineType,
  RecruitmentFieldEvidence,
  ResumeComparisonResponse,
  ResumeParsedResponse,
  ResumeSkillItem,
  ResumeSummary,
  SkillConfirmationStatus,
  SkillGapAnalysis,
  SkillProficiency,
  SourceItem,
} from "../types/api";

export type ApplicationType = "PRIVATE_JOB" | "GOVERNMENT_JOB" | "GOVERNMENT_EXAM";

export type ApplicationStatus =
  | "INTERESTED"
  | "ELIGIBILITY_REVIEW"
  | "READY_TO_APPLY"
  | "APPLIED"
  | "FEE_PENDING"
  | "SUBMITTED"
  | "EXAM_SCHEDULED"
  | "INTERVIEW_SCHEDULED"
  | "SELECTED"
  | "REJECTED"
  | "WITHDRAWN"
  | "EXPIRED";

export interface ApplicationItem {
  id: string;
  user_id: string | null;
  opportunity_id: string | null;
  recruitment_post_id: string | null;
  resume_id?: string | null;
  application_type: ApplicationType;
  title_snapshot: string;
  organization_snapshot: string;
  source_url_snapshot: string | null;
  status: ApplicationStatus;
  priority: "LOW" | "MEDIUM" | "HIGH" | "URGENT";
  application_opening_date: string | null;
  application_deadline: string | null;
  fee_payment_deadline: string | null;
  submission_date: string | null;
  application_reference: string | null;
  exam_date: string | null;
  interview_date: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApplicationSummary {
  total: number;
  interested: number;
  ready_to_apply: number;
  applied_or_submitted: number;
  upcoming_examinations: number;
  upcoming_interviews: number;
  selected: number;
  rejected: number;
  expired: number;
  requiring_attention: number;
}

export interface AlertItem {
  id: string;
  alert_type: string;
  severity: "INFO" | "WARNING" | "URGENT";
  status: "PENDING" | "SENT" | "READ" | "DISMISSED" | "FAILED";
  title: string;
  message: string;
  application_id: string | null;
  opportunity_id: string | null;
  event_date: string | null;
  read_at: string | null;
  acknowledged_at: string | null;
  dismissed_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface AlertSummary {
  total: number;
  unread: number;
  urgent: number;
  acknowledged: number;
  dismissed: number;
  by_category: Record<string, number>;
}

export interface DigestRecord {
  id: string;
  digest_date: string;
  timezone: string;
  delivery_status: string;
  summary_json: {
    digest_date: string;
    new_opportunities: Array<{ id: string; title: string; organization: string; pay_status: string; verification_status: string }>;
    government_notices: Array<{ id: string; title: string; organization: string; category: string; verification_status: string }>;
    application_deadlines: Array<{ application_id: string; title: string; organization: string; date: string; status: string }>;
    fee_deadlines: Array<{ application_id: string; title: string; organization: string; date: string; status: string }>;
    upcoming_examinations: Array<{ application_id: string; title: string; organization: string; date: string }>;
    upcoming_interviews: Array<{ application_id: string; title: string; organization: string; date: string }>;
    corrigenda_updates: Array<{ relationship_id: string; opportunity_id: string; type: string; title: string; verification_status: string }>;
    applications_requiring_action: Array<{ application_id: string; title: string; organization: string; status: string }>;
    eligibility_changes: Array<{ alert_id: string; title: string; severity: string }>;
    source_monitoring_issues: Array<{ source_id: string; source_name: string; error_message: string | null }>;
    skill_gap_highlights?: Array<{
      analysis_id: string;
      opportunity_id: string;
      title: string;
      summary_counts: Record<string, number>;
      analyzed_at: string;
    }>;
  };
  generated_at: string;
}

export interface AuthUser {
  id: string;
  email: string;
  username: string | null;
  role: string;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AuthSessionResponse {
  user: AuthUser;
  session_expires_at: string;
  csrf_token: string;
}

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, "") || "http://localhost:8000/api/v1";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

let unauthorizedHandler: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null): void {
  unauthorizedHandler = fn;
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "API_ERROR") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const method = (init?.method || "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };

  if (!SAFE_METHODS.has(method)) {
    const csrf = readCookie("careeros_csrf");
    if (csrf && !headers["X-CSRF-Token"]) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  const response = await fetch(url, {
    ...init,
    method,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code = `HTTP_${response.status}`;
    try {
      const errBody = await response.json();
      if (errBody?.error?.message) {
        message = errBody.error.message;
        code = errBody.error.code || code;
      }
    } catch {
      // Ignore JSON parsing failure for non-JSON error responses.
    }

    if (response.status === 401 && path !== "/auth/login" && path !== "/auth/me") {
      unauthorizedHandler?.();
    }
    throw new ApiError(message, response.status, code);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export interface OpportunityFilters {
  pipeline?: PipelineType;
  category?: OpportunityCategory;
  opportunity_type?: OpportunityType;
  status?: OpportunityStatus;
  pay_status?: PayStatus;
  geographic_scope?: GeographicScope;
  work_mode?: "ONSITE" | "HYBRID" | "REMOTE" | "UNKNOWN";
  state?: string;
  department?: string;
  organization?: string;
  specialization?: string;
  experience_category?: string;
  graduation_year?: number;
  fresher_only?: boolean;
  internship_only?: boolean;
  graduate_programme_only?: boolean;
  core_engineering_only?: boolean;
  data_ai_only?: boolean;
  closing_within_days?: number;
  sort?: "deadline" | "recent" | "fresher_priority";
  search?: string;
  limit?: number;
  offset?: number;
}

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== "") {
      qs.set(key, String(value));
    }
  });
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

export const careerosApi = {
  baseUrl: API_BASE_URL,

  getHealth(): Promise<HealthResponse> {
    return request<HealthResponse>("/health");
  },

  login(identifier: string, password: string): Promise<AuthSessionResponse> {
    return request<AuthSessionResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    });
  },

  logout(): Promise<void> {
    return request<void>("/auth/logout", { method: "POST" });
  },

  getMe(): Promise<AuthUser> {
    return request<AuthUser>("/auth/me");
  },

  changePassword(current_password: string, new_password: string): Promise<void> {
    return request<void>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    });
  },

  getDashboardSummary(): Promise<DashboardSummary> {
    return request<DashboardSummary>("/dashboard/summary");
  },

  getSources(params?: {
    pipeline?: PipelineType;
    category?: OpportunityCategory;
    is_active?: boolean;
  }): Promise<PaginatedResponse<SourceItem>> {
    return request<PaginatedResponse<SourceItem>>(
      `/sources${buildQuery({ ...params })}`
    );
  },

  triggerSourceCheck(sourceId: string): Promise<unknown> {
    return request(`/sources/${sourceId}/check`, { method: "POST" });
  },

  runMonitorBatch(): Promise<{ id: string; status: string; sources_targeted: number; sources_succeeded: number; sources_failed: number }> {
    return request("/monitor/run", { method: "POST", body: JSON.stringify({}) });
  },

  getMonitorRuns(): Promise<PaginatedResponse<{
    id: string;
    trigger_type: string;
    status: string;
    started_at: string;
    completed_at: string | null;
    sources_targeted: number;
    sources_succeeded: number;
    sources_failed: number;
    items_discovered: number;
    items_new: number;
  }>> {
    return request("/monitor/runs?limit=15");
  },

  getOpportunities(
    filters: OpportunityFilters = {}
  ): Promise<PaginatedResponse<OpportunitySummary>> {
    return request<PaginatedResponse<OpportunitySummary>>(
      `/opportunities${buildQuery({ ...filters })}`
    );
  },

  getProfile(): Promise<CandidateProfile> {
    return request<CandidateProfile>("/candidate-profile");
  },

  updateProfile(payload: CandidateProfileUpdatePayload): Promise<CandidateProfile> {
    return request<CandidateProfile>("/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getGovernmentNotices(params?: {
    category?: OpportunityCategory;
    has_corrigendum?: boolean;
    search?: string;
    limit?: number;
  }): Promise<PaginatedResponse<GovernmentNoticeSummary>> {
    return request<PaginatedResponse<GovernmentNoticeSummary>>(
      `/government-notices${buildQuery({ ...params })}`
    );
  },

  getGovernmentNoticeDetail(id: string): Promise<GovernmentNoticeDetail> {
    return request<GovernmentNoticeDetail>(`/government-notices/${id}`);
  },

  getGovernmentNoticeEvidence(id: string): Promise<RecruitmentFieldEvidence[]> {
    return request<RecruitmentFieldEvidence[]>(`/government-notices/${id}/evidence`);
  },

  verifyEvidence(
    noticeId: string,
    evidenceId: string,
    payload: { new_status: FieldVerificationStatus; reviewer_notes?: string }
  ): Promise<unknown> {
    return request(`/government-notices/${noticeId}/evidence/${evidenceId}/verify`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  resolveEvidenceConflict(
    noticeId: string,
    evidenceId: string,
    payload: { resolution_explanation: string; reviewer_notes?: string }
  ): Promise<unknown> {
    return request(`/government-notices/${noticeId}/evidence/${evidenceId}/resolve-conflict`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  evaluateEligibility(payload: {
    opportunity_id: string;
    recruitment_post_id?: string | null;
  }): Promise<EligibilityEvaluation> {
    return request<EligibilityEvaluation>("/eligibility/evaluate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getOpportunityEvaluations(
    opportunityId: string
  ): Promise<PaginatedResponse<EligibilityEvaluation>> {
    return request<PaginatedResponse<EligibilityEvaluation>>(
      `/eligibility/opportunities/${opportunityId}`
    );
  },

  // --- Applications ---
  getApplications(params?: {
    application_type?: ApplicationType;
    status?: ApplicationStatus;
    search?: string;
    limit?: number;
  }): Promise<PaginatedResponse<ApplicationItem>> {
    return request<PaginatedResponse<ApplicationItem>>(
      `/applications${buildQuery({ ...params })}`
    );
  },

  getApplicationSummary(): Promise<ApplicationSummary> {
    return request<ApplicationSummary>("/applications/summary");
  },

  createApplication(payload: {
    organization: string;
    title: string;
    application_type: ApplicationType;
    resume_id?: string | null;
    status?: ApplicationStatus;
    application_url?: string | null;
    application_deadline?: string | null;
    fee_payment_deadline?: string | null;
    exam_date?: string | null;
    interview_date?: string | null;
    application_reference?: string | null;
    notes?: string | null;
  }): Promise<ApplicationItem> {
    return request<ApplicationItem>("/applications", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateApplication(
    id: string,
    payload: Partial<{
      organization: string;
      title: string;
      resume_id: string | null;
      status: ApplicationStatus;
      application_deadline: string | null;
      fee_payment_deadline: string | null;
      submission_date: string | null;
      exam_date: string | null;
      interview_date: string | null;
      application_reference: string | null;
      notes: string | null;
    }>
  ): Promise<ApplicationItem> {
    return request<ApplicationItem>(`/applications/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  deleteApplication(id: string): Promise<void> {
    return request<void>(`/applications/${id}`, { method: "DELETE" });
  },

  // --- Alerts ---
  getAlerts(params?: {
    alert_type?: string;
    status?: string;
    limit?: number;
  }): Promise<PaginatedResponse<AlertItem>> {
    return request<PaginatedResponse<AlertItem>>(`/alerts${buildQuery({ ...params })}`);
  },

  getAlertSummary(): Promise<AlertSummary> {
    return request<AlertSummary>("/alerts/summary");
  },

  markAlertRead(id: string): Promise<AlertItem> {
    return request<AlertItem>(`/alerts/${id}/read`, { method: "POST" });
  },

  dismissAlert(id: string): Promise<AlertItem> {
    return request<AlertItem>(`/alerts/${id}/dismiss`, { method: "POST" });
  },

  generateAlerts(): Promise<{ created_count: number; skipped_duplicates: number }> {
    return request("/alerts/generate", { method: "POST", body: JSON.stringify({}) });
  },

  // --- Daily Digest ---
  getTodayDigest(): Promise<DigestRecord> {
    return request<DigestRecord>("/digest/today");
  },

  getDigestHistory(): Promise<PaginatedResponse<DigestRecord>> {
    return request<PaginatedResponse<DigestRecord>>("/digest/history");
  },

  generateDigest(forceRefresh = true): Promise<DigestRecord> {
    return request<DigestRecord>("/digest/generate", {
      method: "POST",
      body: JSON.stringify({ force_refresh: forceRefresh }),
    });
  },

  // --- Milestone 5: Resume Intelligence & Skill Gap Analysis ---
  async uploadResume(payload: {
    file: File;
    title?: string;
    version_label?: string;
    activate?: boolean;
  }): Promise<ResumeSummary> {
    const form = new FormData();
    form.append("file", payload.file);
    if (payload.title) form.append("title", payload.title);
    if (payload.version_label) form.append("version_label", payload.version_label);
    form.append("activate", String(Boolean(payload.activate)));

    const headers: Record<string, string> = { Accept: "application/json" };
    const csrf = readCookie("careeros_csrf");
    if (csrf) headers["X-CSRF-Token"] = csrf;

    const response = await fetch(`${API_BASE_URL}/resumes/upload`, {
      method: "POST",
      headers,
      body: form,
      credentials: "include",
    });
    if (!response.ok) {
      let message = `Upload failed (${response.status})`;
      let code = `HTTP_${response.status}`;
      try {
        const errBody = await response.json();
        if (errBody?.error?.message) {
          message = errBody.error.message;
          code = errBody.error.code || code;
        }
      } catch {
        // Ignore JSON parse errors
      }
      if (response.status === 401) unauthorizedHandler?.();
      throw new ApiError(message, response.status, code);
    }
    return (await response.json()) as ResumeSummary;
  },

  getResumes(): Promise<PaginatedResponse<ResumeSummary>> {
    return request<PaginatedResponse<ResumeSummary>>("/resumes?limit=50");
  },

  getResumeParsed(resumeId: string): Promise<ResumeParsedResponse> {
    return request<ResumeParsedResponse>(`/resumes/${resumeId}/parsed`);
  },

  getResumeSkills(
    resumeId: string,
    confirmationStatus?: SkillConfirmationStatus
  ): Promise<ResumeSkillItem[]> {
    return request<ResumeSkillItem[]>(
      `/resumes/${resumeId}/skills${buildQuery({ confirmation_status: confirmationStatus })}`
    );
  },

  activateResume(resumeId: string): Promise<ResumeSummary> {
    return request<ResumeSummary>(`/resumes/${resumeId}/activate`, { method: "POST" });
  },

  reparseResume(resumeId: string): Promise<ResumeSummary> {
    return request<ResumeSummary>(`/resumes/${resumeId}/reparse`, { method: "POST" });
  },

  deleteResume(resumeId: string): Promise<void> {
    return request<void>(`/resumes/${resumeId}`, { method: "DELETE" });
  },

  getResumeDownloadUrl(resumeId: string): string {
    return `${API_BASE_URL}/resumes/${resumeId}/download`;
  },

  confirmResumeSkill(
    resumeId: string,
    skillId: string,
    proficiency: SkillProficiency = "UNKNOWN"
  ): Promise<ResumeSkillItem> {
    return request<ResumeSkillItem>(`/resumes/${resumeId}/skills/${skillId}/confirm`, {
      method: "POST",
      body: JSON.stringify({ proficiency }),
    });
  },

  rejectResumeSkill(resumeId: string, skillId: string): Promise<ResumeSkillItem> {
    return request<ResumeSkillItem>(`/resumes/${resumeId}/skills/${skillId}/reject`, {
      method: "POST",
    });
  },

  compareResumes(leftId: string, rightId: string): Promise<ResumeComparisonResponse> {
    return request<ResumeComparisonResponse>(
      `/resumes/compare${buildQuery({ left_id: leftId, right_id: rightId })}`
    );
  },

  analyzeSkillGap(payload: {
    resume_id: string;
    opportunity_id: string;
    recruitment_post_id?: string | null;
  }): Promise<SkillGapAnalysis> {
    return request<SkillGapAnalysis>("/skill-gaps/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getOpportunitySkillGaps(opportunityId: string): Promise<PaginatedResponse<SkillGapAnalysis>> {
    return request<PaginatedResponse<SkillGapAnalysis>>(
      `/skill-gaps/opportunities/${opportunityId}?limit=10`
    );
  },

  // --- Milestone 6: AI Career Assistant ---
  createAssistantConversation(title?: string): Promise<AssistantConversationSummary> {
    return request<AssistantConversationSummary>("/assistant/conversations", {
      method: "POST",
      body: JSON.stringify({ title: title || null }),
    });
  },

  getAssistantConversations(): Promise<PaginatedResponse<AssistantConversationSummary>> {
    return request<PaginatedResponse<AssistantConversationSummary>>("/assistant/conversations?limit=50");
  },

  getAssistantConversation(id: string): Promise<AssistantConversationDetail> {
    return request<AssistantConversationDetail>(`/assistant/conversations/${id}`);
  },

  deleteAssistantConversation(id: string): Promise<void> {
    return request<void>(`/assistant/conversations/${id}`, { method: "DELETE" });
  },

  sendAssistantMessage(conversationId: string, content: string): Promise<AssistantSendResponse> {
    return request<AssistantSendResponse>(`/assistant/conversations/${conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
  },

  approveAssistantAction(approvalId: string): Promise<AssistantApprovalItem> {
    return request<AssistantApprovalItem>(`/assistant/approvals/${approvalId}/approve`, {
      method: "POST",
    });
  },

  rejectAssistantAction(approvalId: string): Promise<AssistantApprovalItem> {
    return request<AssistantApprovalItem>(`/assistant/approvals/${approvalId}/reject`, {
      method: "POST",
    });
  },

  reindexAssistantKnowledge(): Promise<{
    public_indexed: number;
    private_indexed: number;
    skipped_ocr_required: number;
    vector_backend: string;
    embedding_model: string;
  }> {
    return request("/assistant/knowledge/reindex", { method: "POST" });
  },

  // --- Milestone 7: Matching, Recommendations & Career Analytics ---
  getCareerDashboard(): Promise<CareerDashboardData> {
    return request<CareerDashboardData>("/analytics/dashboard");
  },

  recalculateMatches(onlyStale = false): Promise<{ calculated: number; skipped_fresh: number; scoring_version: string }> {
    return request("/matching/recalculate", {
      method: "POST",
      body: JSON.stringify({ only_stale: onlyStale }),
    });
  },

  generateRecommendations(): Promise<{ created: number; algorithm_version: string }> {
    return request("/recommendations/generate", { method: "POST" });
  },

  markRecommendationViewed(id: string): Promise<unknown> {
    return request(`/recommendations/${id}/view`, { method: "POST" });
  },

  dismissRecommendation(id: string): Promise<unknown> {
    return request(`/recommendations/${id}/dismiss`, { method: "POST" });
  },

  actionRecommendation(id: string): Promise<unknown> {
    return request(`/recommendations/${id}/action`, { method: "POST" });
  },

  submitRecommendationFeedback(
    id: string,
    feedback_type: string,
    comment?: string
  ): Promise<unknown> {
    return request(`/recommendations/${id}/feedback`, {
      method: "POST",
      body: JSON.stringify({ feedback_type, comment: comment || null }),
    });
  },
};
