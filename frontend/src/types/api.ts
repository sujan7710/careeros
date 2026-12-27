export type PipelineType = "PRIVATE" | "GOVERNMENT";

export type OpportunityCategory =
  | "PRIVATE"
  | "BANKING"
  | "SSC"
  | "PSU"
  | "RAILWAYS"
  | "TNPSC"
  | "UPSC"
  | "CENTRAL_GOVT";

export type OpportunityType =
  | "DIRECT_JOB"
  | "INTERNSHIP"
  | "GOVT_RECRUITMENT"
  | "COMPETITIVE_EXAM";

export type PayStatus = "DISCLOSED" | "PAY_NOT_DISCLOSED" | "UNKNOWN";

export type OpportunityStatus = "ACTIVE" | "EXPIRED" | "CANCELLED" | "DRAFT" | "UNKNOWN";

export type GeographicScope =
  | "ALL_INDIA"
  | "TAMIL_NADU"
  | "STATE_SPECIFIC"
  | "INTERNATIONAL"
  | "UNKNOWN";

export type SourceCheckStatus = "SUCCESS" | "PARTIAL" | "FAILED" | "RATE_LIMITED" | "SKIPPED";

export type EducationStatus =
  | "PURSUING"
  | "FINAL_YEAR"
  | "GRADUATED"
  | "POST_GRADUATE"
  | "UNKNOWN";

export type SkillProficiency = "BEGINNER" | "INTERMEDIATE" | "ADVANCED" | "EXPERT" | "UNKNOWN";

export type FieldVerificationStatus =
  | "VERIFIED"
  | "UNVERIFIED"
  | "UNKNOWN"
  | "CONFLICTING"
  | "OCR_REQUIRED";

export type DocumentExtractionStatus =
  | "PENDING"
  | "EXTRACTED"
  | "OCR_REQUIRED"
  | "NOT_APPLICABLE"
  | "FAILED";

export interface GovernmentNoticeSummary {
  id: string;
  title: string;
  organization: string;
  department: string | null;
  category: OpportunityCategory;
  advertisement_number: string | null;
  source_url: string;
  status: OpportunityStatus;
  publication_date: string | null;
  application_opening_date: string | null;
  application_deadline: string | null;
  fee_payment_deadline: string | null;
  examination_date: string | null;
  vacancies_count: number | null;
  pay_level: string | null;
  basic_pay: string | null;
  posts_count: number;
  version_number: number;
  has_corrigendum: boolean;
  has_conflict: boolean;
  document_status: DocumentExtractionStatus | null;
  verification_status: FieldVerificationStatus;
  first_seen_at: string;
  last_seen_at: string;
}

export interface RecruitmentFieldEvidence {
  id: string;
  field_name: string;
  extracted_value_text: string | null;
  source_url: string;
  page_number: number | null;
  evidence_text: string;
  extraction_method: string;
  verification_status: FieldVerificationStatus;
  created_at: string;
}

export interface RecruitmentPost {
  id: string;
  post_name: string;
  vacancies_count: number | null;
  required_degree: string | null;
  required_specialization: string | null;
  min_age: number | null;
  max_age: number | null;
  age_cutoff_date: string | null;
  pay_level: string | null;
  basic_pay: string | null;
  verification_status: FieldVerificationStatus;
}

export interface GovernmentNoticeDetail extends GovernmentNoticeSummary {
  allowances_info: string | null;
  eligibility_summary: string | null;
  evidence_count: number;
  changes_count: number;
  posts: RecruitmentPost[];
}

export type EligibilityStatus = "ELIGIBLE" | "INELIGIBLE" | "UNKNOWN" | "NEEDS_REVIEW";

export interface EligibilityCheckItem {
  id: string;
  field_name: string;
  status: EligibilityStatus;
  is_mandatory: boolean;
  reason: string;
  candidate_value_json: unknown;
  required_value_json: unknown;
  evidence_ids_json: string[];
  verification_status: FieldVerificationStatus;
}

export interface EligibilityEvaluation {
  id: string;
  profile_id: string;
  profile_version_number: number;
  opportunity_id: string;
  recruitment_post_id: string | null;
  overall_status: EligibilityStatus;
  rules_engine_version: string;
  unknown_fields_json: string[];
  conflicting_fields_json: string[];
  evaluated_at: string;
  checks: EligibilityCheckItem[];
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app_name: string;
  version: string;
  environment: string;
  timestamp_utc: string;
  database: {
    status: "connected" | "unavailable";
    dialect: string;
    error_type: string | null;
  };
}

export interface SourceCheckSummary {
  id: string;
  started_at: string;
  completed_at: string | null;
  status: SourceCheckStatus;
  http_status: number | null;
  items_discovered: number;
  items_new: number;
  items_updated: number;
  error_message: string | null;
}

export interface SourceItem {
  id: string;
  name: string;
  pipeline: PipelineType;
  source_type: string;
  category: OpportunityCategory;
  connector_key: string;
  review_status?: string;
  base_url: string;
  robots_policy_url: string | null;
  rate_limit_rpm: number;
  check_interval_minutes: number;
  is_active: boolean;
  last_checked_at: string | null;
  last_successful_check_at?: string | null;
  last_status: SourceCheckStatus | null;
  description: string | null;
  latest_check: SourceCheckSummary | null;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface OpportunitySummary {
  id: string;
  source_id: string;
  source_name: string | null;
  external_id: string;
  source_url: string;
  pipeline: PipelineType;
  opportunity_type: OpportunityType;
  category: OpportunityCategory;
  title: string;
  organization: string;
  department: string | null;
  advertisement_number: string | null;
  location_text: string | null;
  state: string | null;
  country: string | null;
  work_mode: string;
  geographic_scope: GeographicScope;
  pay_status: PayStatus;
  pay_currency: string | null;
  compensation_min_annual: string | null;
  compensation_max_annual: string | null;
  pay_level: string | null;
  basic_pay: string | null;
  allowances_info: string | null;
  published_at: string | null;
  application_start_at: string | null;
  application_deadline_at: string | null;
  fee_payment_deadline_at: string | null;
  exam_date_at: string | null;
  vacancies_count: number | null;
  status: OpportunityStatus;
  is_verified: boolean;
  first_seen_at: string;
  last_seen_at: string;
  current_version_number: number;
  metadata_json?: Record<string, unknown>;
}

export interface CategoryCount {
  category: OpportunityCategory;
  count: number;
}

export interface DepartmentCount {
  department: string;
  count: number;
}

export interface SourceCount {
  source_id: string;
  source_name: string;
  count: number;
}

export interface SourceActivityItem {
  check_id: string;
  source_id: string;
  source_name: string;
  pipeline: PipelineType;
  category: OpportunityCategory;
  status: SourceCheckStatus;
  started_at: string;
  completed_at: string | null;
  items_discovered: number;
  items_new: number;
  error_message: string | null;
}

export type IngestionState =
  | "NO_SOURCES_CONFIGURED"
  | "CONFIGURED_NOT_CHECKED"
  | "COLLECTION_FAILED"
  | "ZERO_RESULTS"
  | "OPPORTUNITIES_AVAILABLE";

export interface PortalDirectoryItem {
  name: string;
  organization: string;
  base_url: string;
  portal_type: string;
  access_method: string;
  authorization_status: string;
  country_coverage: string;
  portal_focus: string | null;
  review_status: string;
}

export interface DashboardSummary {
  total_opportunities: number;
  private_opportunities: number;
  government_opportunities: number;
  competitive_exams: number;
  upcoming_deadlines_7d: number;
  upcoming_deadlines_30d: number;
  applications_tracked: number;
  active_sources: number;
  total_sources: number;
  unread_alerts: number;
  sources_needing_review?: number;
  sources_succeeded?: number;
  sources_failed?: number;
  open_opportunities?: number;
  expired_opportunities?: number;
  deadline_unknown_opportunities?: number;
  fresher_jobs?: number;
  internships?: number;
  graduate_programmes?: number;
  core_engineering_opportunities?: number;
  data_ai_opportunities?: number;
  remote_opportunities?: number;
  verified_application_links?: number;
  links_needing_verification?: number;
  batch_2026_opportunities?: number;
  batch_2027_opportunities?: number;
  unknown_eligibility?: number;
  top10_source_share_pct?: number;
  top20_employer_share_pct?: number;
  last_successful_ingestion_at?: string | null;
  ingestion_state?: IngestionState;
  category_breakdown: CategoryCount[];
  department_breakdown?: DepartmentCount[];
  source_breakdown?: SourceCount[];
  location_breakdown?: Record<string, number>;
  experience_breakdown?: Record<string, number>;
  specialization_breakdown?: Record<string, number>;
  link_verification_breakdown?: Record<string, number>;
  portal_directory?: PortalDirectoryItem[];
  latest_source_activity: SourceActivityItem[];
  generated_at_utc: string;
}

export interface CandidateSkill {
  id?: string;
  name: string;
  category: string | null;
  proficiency: SkillProficiency;
  years_experience: number | string | null;
}

export interface CandidateProfile {
  id: string;
  profile_key: string;
  profile_version: number;
  full_name: string | null;
  email: string | null;
  phone: string | null;
  date_of_birth: string | null;
  nationality: string | null;
  home_state: string | null;
  state_of_domicile: string | null;
  category: string | null;
  gender: string | null;
  degree_level: string | null;
  degree: string | null;
  specialization: string | null;
  university: string | null;
  education_status: EducationStatus | null;
  graduation_date: string | null;
  expected_graduation_date: string | null;
  result_availability_window: string | null;
  cgpa: string | null;
  cgpa_scale: string;
  percentage: string | null;
  active_backlogs: number | null;
  total_experience_months: number | null;
  certificates: string[];
  preferred_roles: string[];
  preferred_locations: string[];
  preferred_gov_categories: OpportunityCategory[];
  min_compensation_annual: string | null;
  compensation_currency: string;
  monitoring_daily_digest: boolean;
  monitoring_urgent_alerts: boolean;
  urgent_alert_days_before: number;
  skills: CandidateSkill[];
  created_at: string;
  updated_at: string;
}

export interface CandidateProfileUpdatePayload {
  full_name: string | null;
  email: string | null;
  phone: string | null;
  date_of_birth: string | null;
  nationality: string | null;
  home_state: string | null;
  state_of_domicile: string | null;
  category: string | null;
  gender: string | null;
  degree_level: string | null;
  degree: string | null;
  specialization: string | null;
  university: string | null;
  education_status: EducationStatus | null;
  graduation_date: string | null;
  expected_graduation_date: string | null;
  result_availability_window: string | null;
  cgpa: number | null;
  cgpa_scale: number;
  percentage: number | null;
  active_backlogs: number | null;
  total_experience_months: number | null;
  certificates: string[];
  preferred_roles: string[];
  preferred_locations: string[];
  preferred_gov_categories: OpportunityCategory[];
  min_compensation_annual: number | null;
  compensation_currency: string;
  monitoring_daily_digest: boolean;
  monitoring_urgent_alerts: boolean;
  urgent_alert_days_before: number;
  skills: Array<{
    name: string;
    category: string | null;
    proficiency: SkillProficiency;
    years_experience: number | null;
  }>;
}

export type ResumeExtractionStatus =
  | "PENDING"
  | "SUCCESS"
  | "PARTIAL"
  | "FAILED"
  | "OCR_REQUIRED";

export type SkillConfirmationStatus = "PENDING" | "CONFIRMED" | "REJECTED";

export type SkillRequirementLevel = "MANDATORY" | "PREFERRED" | "UNKNOWN";

export type SkillGapStatus =
  | "MATCHED"
  | "PARTIAL_MATCH"
  | "MISSING"
  | "UNKNOWN"
  | "NEEDS_REVIEW";

export interface ResumeSkillCounts {
  total: number;
  confirmed: number;
  pending: number;
  rejected: number;
}

export interface ResumeSummary {
  id: string;
  version_number: number;
  title: string;
  version_label: string | null;
  file_name: string;
  content_hash: string | null;
  byte_size: number | null;
  mime_type: string | null;
  extraction_status: ResumeExtractionStatus;
  extraction_method: string | null;
  parser_version: string | null;
  page_count: number | null;
  extraction_error: string | null;
  is_active: boolean;
  skill_counts: ResumeSkillCounts;
  created_at: string;
  updated_at: string;
}

export interface ParsedSectionItem {
  text: string;
  page_number: number;
  evidence_text: string;
}

export interface ResumeParsedResponse {
  id: string;
  version_number: number;
  title: string;
  extraction_status: ResumeExtractionStatus;
  extraction_method: string | null;
  parser_version: string | null;
  page_count: number | null;
  extraction_error: string | null;
  extracted_text: string | null;
  parsed_data: {
    contact?: Record<string, { value: string; page_number: number; evidence_text: string }>;
    summary?: ParsedSectionItem[];
    education?: ParsedSectionItem[];
    experience?: ParsedSectionItem[];
    internships?: ParsedSectionItem[];
    technical_skills_raw?: ParsedSectionItem[];
    projects?: ParsedSectionItem[];
    certifications?: ParsedSectionItem[];
    achievements?: ParsedSectionItem[];
    blank_page_numbers?: number[];
    warnings?: string[];
    pages?: Array<{ page_number: number; text: string; is_blank: boolean; char_count: number }>;
  };
  metadata: Record<string, unknown>;
}

export interface ResumeSkillItem {
  id: string;
  resume_id: string;
  original_text: string;
  normalized_name: string;
  category: string;
  is_explicit: boolean;
  page_number: number | null;
  evidence_text: string | null;
  confidence_score: string | null;
  confirmation_status: SkillConfirmationStatus;
  confirmed_at: string | null;
  candidate_skill_id: string | null;
  created_at: string;
}

export interface ResumeCompareSide {
  id: string;
  title: string;
  version_number: number;
  extraction_status: ResumeExtractionStatus;
  page_count: number | null;
  skill_count: number;
  section_counts: Record<string, number>;
}

export interface ResumeComparisonResponse {
  left: ResumeCompareSide;
  right: ResumeCompareSide;
  shared_skills: string[];
  only_in_left: string[];
  only_in_right: string[];
}

export interface SkillGapItem {
  id: string;
  requirement_text: string;
  normalized_skill: string | null;
  requirement_level: SkillRequirementLevel;
  status: SkillGapStatus;
  explanation: string;
  opportunity_evidence: string | null;
  resume_evidence: string | null;
  resume_page_number: number | null;
  source_skill_id: string | null;
}

export interface SkillGapAnalysis {
  id: string;
  resume_id: string;
  opportunity_id: string;
  recruitment_post_id: string | null;
  analyzer_version: string;
  summary_counts_json: Record<string, number>;
  overall_note: string;
  analyzed_at: string;
  items: SkillGapItem[];
}

export interface AssistantCitation {
  chunk_id: string;
  knowledge_type: string;
  title: string;
  excerpt: string;
  score: number;
  verification_status: FieldVerificationStatus;
  opportunity_id: string | null;
  recruitment_post_id: string | null;
  document_id: string | null;
  source_url: string | null;
  page_number: number | null;
  version_info: string | null;
}

export interface AssistantToolTrace {
  tool: string;
  ok: boolean;
  error: string | null;
}

export interface AssistantMessageItem {
  id: string;
  conversation_id: string;
  role: "USER" | "ASSISTANT" | "SYSTEM";
  content: string;
  intent: string | null;
  agent_run_id: string | null;
  citations_json: AssistantCitation[];
  tool_trace_json: AssistantToolTrace[];
  structured_data_json: Record<string, unknown>;
  error_message: string | null;
  is_llm_generated: boolean;
  model_provider: string | null;
  model_name: string | null;
  created_at: string;
}

export interface AssistantApprovalItem {
  id: string;
  conversation_id: string;
  message_id: string | null;
  action_type: string;
  action_summary: string;
  payload_json: Record<string, unknown>;
  payload_hash: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED" | "EXECUTED" | "FAILED";
  expires_at: string;
  decided_at: string | null;
  executed_at: string | null;
  execution_result_json: Record<string, unknown> | null;
  created_at: string;
}

export interface AssistantConversationSummary {
  id: string;
  title: string;
  summary_text: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface AssistantConversationDetail extends AssistantConversationSummary {
  messages: AssistantMessageItem[];
  approvals: AssistantApprovalItem[];
}

export interface AssistantSendResponse {
  message: AssistantMessageItem;
  approval_request: AssistantApprovalItem | null;
}

export interface CareerDashboardData {
  opportunity_intelligence: {
    total_active_opportunities: number;
    government_opportunities: number;
    private_opportunities: number;
    newly_discovered_7d: number;
    high_relevance_matches: number;
  };
  match_analytics: {
    total_matches: number;
    high_relevance_count: number;
    stale_count: number;
    score_distribution: Record<string, number>;
    eligibility_breakdown: Record<string, number>;
    scoring_version: string;
    top_matches: Array<{
      opportunity_id: string;
      title: string;
      organization: string;
      pipeline: string;
      match_score: string | null;
      coverage_pct: string | null;
      eligibility_status: string;
      unknown_factors: string[];
      scoring_version: string;
    }>;
  };
  skill_intelligence: {
    sample_size: number;
    opportunities_with_parseable_skills: number;
    insufficient_data: boolean;
    note: string;
    candidate_confirmed_skill_count: number;
    candidate_demand_coverage_pct: number | null;
    top_skills: Array<{
      skill: string;
      total_mentions: number;
      required_count: number;
      preferred_count: number;
      share_of_parsed_opps_pct: number;
      candidate_has_confirmed: boolean;
    }>;
    recommended_skills: Array<{
      skill: string;
      required_count: number;
      preferred_count: number;
      total_mentions: number;
      sample_size: number;
      reason: string;
    }>;
  };
  application_analytics: {
    overview: {
      total_applications: number;
      unique_linked_opportunities: number;
      manual_applications: number;
      status_distribution: Record<string, number>;
    };
    funnel: {
      total_applications: number;
      stages: Array<{ stage: string; count: number; conversion_from_prev_pct: number | null }>;
      transition_history_records: number;
      note: string;
    };
    activity: {
      weekly: Array<{ period: string; count: number }>;
      monthly: Array<{ period: string; count: number }>;
    };
  };
  priority_intelligence: {
    reference_date_ist: string;
    timezone: string;
    counts_by_urgency: Record<string, number>;
    items: Array<{
      source: string;
      entity_id: string;
      title: string;
      organization: string;
      date_kind: string;
      date: string;
      days_remaining: number;
      urgency: "EXPIRED" | "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
      verification_status: string;
    }>;
  };
  recommendations: Array<{
    id: string;
    rec_type: string;
    status: string;
    priority: string;
    title: string;
    description: string;
    reason: string;
    evidence_json: Record<string, unknown>;
    opportunity_id: string | null;
    related_skill: string | null;
    feedback_type: string | null;
    created_at: string;
  }>;
}

