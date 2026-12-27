import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OpportunitiesPage } from "./OpportunitiesPage";
import { ResumesPage } from "./ResumesPage";
import { careerosApi } from "../services/api";

vi.mock("../services/api", async () => {
  const actual = await vi.importActual<typeof import("../services/api")>("../services/api");
  return {
    ...actual,
    careerosApi: {
      ...actual.careerosApi,
      getResumes: vi.fn(),
      getResumeParsed: vi.fn(),
      getResumeSkills: vi.fn(),
      uploadResume: vi.fn(),
      activateResume: vi.fn(),
      confirmResumeSkill: vi.fn(),
      rejectResumeSkill: vi.fn(),
      deleteResume: vi.fn(),
      reparseResume: vi.fn(),
      compareResumes: vi.fn(),
      getOpportunities: vi.fn(),
      getOpportunitySkillGaps: vi.fn(),
      analyzeSkillGap: vi.fn(),
    },
  };
});

const SAMPLE_RESUME_V1 = {
  id: "res-1",
  version_number: 1,
  title: "Backend CV",
  version_label: "v1",
  file_name: "backend.pdf",
  content_hash: "abc123",
  byte_size: 4096,
  mime_type: "application/pdf",
  extraction_status: "SUCCESS" as const,
  extraction_method: "pypdf_text",
  parser_version: "1.0.0",
  page_count: 2,
  extraction_error: null,
  is_active: true,
  skill_counts: { total: 1, confirmed: 0, pending: 1, rejected: 0 },
  created_at: "2026-12-26T00:00:00Z",
  updated_at: "2026-12-26T00:00:00Z",
};

describe("Milestone 5 pages", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => cleanup());

  it("uploads resume, selects version, views parsed text, and confirms extracted skill", async () => {
    const v2 = { ...SAMPLE_RESUME_V1, id: "res-2", version_number: 2, title: "ML CV", is_active: false };
    vi.mocked(careerosApi.getResumes).mockResolvedValue({
      items: [v2, SAMPLE_RESUME_V1],
      total: 2,
      limit: 50,
      offset: 0,
    });
    vi.mocked(careerosApi.getResumeParsed).mockResolvedValue({
      id: "res-1",
      version_number: 1,
      title: "Backend CV",
      extraction_status: "SUCCESS",
      extraction_method: "pypdf_text",
      parser_version: "1.0.0",
      page_count: 2,
      extraction_error: null,
      extracted_text: "Python, PostgreSQL experience",
      parsed_data: {
        education: [{ text: "B.E. CSE", page_number: 1, evidence_text: "B.E. CSE" }],
      },
      metadata: { ocr_enabled: false },
    });
    vi.mocked(careerosApi.getResumeSkills).mockResolvedValue([
      {
        id: "sk-1",
        resume_id: "res-1",
        original_text: "postgres",
        normalized_name: "PostgreSQL",
        category: "Databases",
        is_explicit: true,
        page_number: 1,
        evidence_text: "Skills: Python, postgres",
        confidence_score: "0.95",
        confirmation_status: "PENDING",
        confirmed_at: null,
        candidate_skill_id: null,
        created_at: "2026-12-26T00:00:00Z",
      },
    ]);
    vi.mocked(careerosApi.confirmResumeSkill).mockResolvedValue({
      id: "sk-1",
      resume_id: "res-1",
      original_text: "postgres",
      normalized_name: "PostgreSQL",
      category: "Databases",
      is_explicit: true,
      page_number: 1,
      evidence_text: "Skills: Python, postgres",
      confidence_score: "0.95",
      confirmation_status: "CONFIRMED",
      confirmed_at: "2026-12-26T01:00:00Z",
      candidate_skill_id: "cs-1",
      created_at: "2026-12-26T00:00:00Z",
    });
    vi.mocked(careerosApi.activateResume).mockResolvedValue({ ...v2, is_active: true });
    vi.mocked(careerosApi.uploadResume).mockResolvedValue({ ...v2, id: "res-3", version_number: 3 });

    render(<ResumesPage />);

    // Wait for extracted skill & version history
    await waitFor(() => expect(screen.getByText("PostgreSQL")).toBeTruthy());
    expect(screen.getByText(/Raw: "postgres"/i)).toBeTruthy();

    // Confirm skill triggers confirmation API
    fireEvent.click(screen.getByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => expect(careerosApi.confirmResumeSkill).toHaveBeenCalledWith("res-1", "sk-1"));

    // Activate v2 triggers activateResume
    fireEvent.click(screen.getByRole("button", { name: /Set Active/i }));
    await waitFor(() => expect(careerosApi.activateResume).toHaveBeenCalledWith("res-2"));

    // Switch to Parsed Sections tab
    fireEvent.click(screen.getByRole("button", { name: /Parsed Sections/i }));
    await waitFor(() => expect(screen.getByText("B.E. CSE")).toBeTruthy());

    // Upload a new PDF file
    const fileInput = screen.getByLabelText(/PDF File/i);
    const pdfFile = new File(["%PDF-1.4 demo"], "new_cv.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [pdfFile] } });
    fireEvent.change(screen.getByLabelText(/^Title$/i), { target: { value: "Systems CV" } });
    fireEvent.click(screen.getByRole("button", { name: /Upload PDF/i }));
    await waitFor(() =>
      expect(careerosApi.uploadResume).toHaveBeenCalledWith(
        expect.objectContaining({ file: pdfFile, title: "Systems CV" })
      )
    );
  });

  it("displays explainable skill gap analysis on OpportunitiesPage", async () => {
    vi.mocked(careerosApi.getOpportunities).mockResolvedValue({
      items: [
        {
          id: "opp-1",
          source_id: "src-1",
          source_name: "Test Board",
          external_id: "e1",
          source_url: "https://example.com/job/1",
          pipeline: "PRIVATE",
          opportunity_type: "DIRECT_JOB",
          category: "PRIVATE",
          title: "Backend Engineer",
          organization: "Acme Corp",
          department: null,
          advertisement_number: null,
          location_text: "Bengaluru",
          state: "Karnataka",
          country: "India",
          work_mode: "HYBRID",
          geographic_scope: "ALL_INDIA",
          pay_status: "PAY_NOT_DISCLOSED",
          pay_currency: null,
          compensation_min_annual: null,
          compensation_max_annual: null,
          pay_level: null,
          basic_pay: null,
          allowances_info: null,
          published_at: null,
          application_start_at: null,
          application_deadline_at: null,
          fee_payment_deadline_at: null,
          exam_date_at: null,
          vacancies_count: null,
          status: "ACTIVE",
          is_verified: false,
          first_seen_at: "2026-12-26T00:00:00Z",
          last_seen_at: "2026-12-26T00:00:00Z",
          current_version_number: 1,
        },
      ],
      total: 1,
      limit: 25,
      offset: 0,
    });
    vi.mocked(careerosApi.getResumes).mockResolvedValue({
      items: [SAMPLE_RESUME_V1],
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.mocked(careerosApi.getOpportunitySkillGaps).mockResolvedValue({
      items: [],
      total: 0,
      limit: 10,
      offset: 0,
    });
    vi.mocked(careerosApi.analyzeSkillGap).mockResolvedValue({
      id: "gap-1",
      resume_id: "res-1",
      opportunity_id: "opp-1",
      recruitment_post_id: null,
      analyzer_version: "1.0.0",
      summary_counts_json: { matched: 1, missing: 1 },
      overall_note: "Informational skill gap comparison only.",
      analyzed_at: "2026-12-26T01:00:00Z",
      items: [
        {
          id: "i1",
          requirement_text: "Kubernetes",
          normalized_skill: "Kubernetes",
          requirement_level: "MANDATORY",
          status: "MISSING",
          explanation: "No resume evidence found for 'Kubernetes'.",
          opportunity_evidence: "Required: Kubernetes",
          resume_evidence: null,
          resume_page_number: null,
          source_skill_id: null,
        },
      ],
    });

    render(<OpportunitiesPage />);
    await waitFor(() => expect(screen.getByText("Backend Engineer")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /Skill Gap/i }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Analyze Skills/i })).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /Analyze Skills/i }));
    await waitFor(() => expect(screen.getByText("Kubernetes")).toBeTruthy());
    expect(screen.getByText("MISSING")).toBeTruthy();
    expect(screen.getByText(/No resume evidence found/i)).toBeTruthy();
  });
});

