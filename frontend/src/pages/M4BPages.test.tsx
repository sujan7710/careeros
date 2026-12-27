import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AlertsPage } from "./AlertsPage";
import { ApplicationsPage } from "./ApplicationsPage";
import { DigestPage } from "./DigestPage";
import { careerosApi } from "../services/api";

vi.mock("../services/api", async () => {
  const actual = await vi.importActual<typeof import("../services/api")>("../services/api");
  return {
    ...actual,
    careerosApi: {
      ...actual.careerosApi,
      getApplications: vi.fn(),
      getApplicationSummary: vi.fn(),
      createApplication: vi.fn(),
      updateApplication: vi.fn(),
      getAlerts: vi.fn(),
      getAlertSummary: vi.fn(),
      markAlertRead: vi.fn(),
      dismissAlert: vi.fn(),
      generateAlerts: vi.fn(),
      getTodayDigest: vi.fn(),
      getDigestHistory: vi.fn(),
      generateDigest: vi.fn(),
      getResumes: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 }),
    },
  };
});

describe("Milestone 4B pages", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => cleanup());

  it("renders applications and handles status update", async () => {
    const appRow = {
      id: "app-1",
      user_id: "u-1",
      opportunity_id: null,
      recruitment_post_id: null,
      application_type: "GOVERNMENT_EXAM" as const,
      title_snapshot: "TNPSC Group II",
      organization_snapshot: "TNPSC",
      source_url_snapshot: null,
      status: "READY_TO_APPLY" as const,
      priority: "HIGH" as const,
      application_opening_date: null,
      application_deadline: "2026-12-30",
      fee_payment_deadline: null,
      submission_date: null,
      application_reference: null,
      exam_date: "2027-02-15",
      interview_date: null,
      notes: null,
      created_at: "2026-12-26T00:00:00Z",
      updated_at: "2026-12-26T00:00:00Z",
    };
    vi.mocked(careerosApi.getApplications).mockResolvedValue({ items: [appRow], total: 1, limit: 50, offset: 0 });
    vi.mocked(careerosApi.getApplicationSummary).mockResolvedValue({
      total: 1,
      interested: 0,
      ready_to_apply: 1,
      applied_or_submitted: 0,
      upcoming_examinations: 1,
      upcoming_interviews: 0,
      selected: 0,
      rejected: 0,
      expired: 0,
      requiring_attention: 0,
    });
    vi.mocked(careerosApi.updateApplication).mockResolvedValue({ ...appRow, status: "SUBMITTED" });

    render(<ApplicationsPage />);
    await waitFor(() => expect(screen.getByText("TNPSC Group II")).toBeTruthy());

    fireEvent.change(screen.getByLabelText("Status for TNPSC Group II"), {
      target: { value: "SUBMITTED" },
    });
    await waitFor(() =>
      expect(careerosApi.updateApplication).toHaveBeenCalledWith("app-1", { status: "SUBMITTED" })
    );
  });

  it("renders alerts and acknowledges via Mark Read", async () => {
    const alert = {
      id: "al-1",
      alert_type: "APPLICATION_DEADLINE",
      severity: "URGENT" as const,
      status: "PENDING" as const,
      title: "Deadline tomorrow: Group II",
      message: "Apply before 2026-12-27",
      application_id: "app-1",
      opportunity_id: null,
      event_date: "2026-12-27",
      read_at: null,
      acknowledged_at: null,
      dismissed_at: null,
      metadata_json: {},
      created_at: "2026-12-26T00:00:00Z",
    };
    vi.mocked(careerosApi.getAlerts).mockResolvedValue({ items: [alert], total: 1, limit: 100, offset: 0 });
    vi.mocked(careerosApi.getAlertSummary).mockResolvedValue({
      total: 1, unread: 1, urgent: 1, acknowledged: 0, dismissed: 0, by_category: { APPLICATION_DEADLINE: 1 },
    });
    vi.mocked(careerosApi.markAlertRead).mockResolvedValue({ ...alert, status: "READ" });

    render(<AlertsPage />);
    await waitFor(() => expect(screen.getByText("Deadline tomorrow: Group II")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /Mark Read/i }));
    await waitFor(() => expect(careerosApi.markAlertRead).toHaveBeenCalledWith("al-1"));
  });

  it("renders daily digest sections cleanly", async () => {
    const digest = {
      id: "dg-1",
      digest_date: "2026-12-26",
      timezone: "Asia/Kolkata",
      delivery_status: "IN_APP_ONLY",
      generated_at: "2026-12-26T02:30:00Z",
      summary_json: {
        digest_date: "2026-12-26",
        new_opportunities: [],
        government_notices: [],
        application_deadlines: [{ application_id: "a1", title: "UPSC CDS", organization: "UPSC", date: "2026-12-29", status: "READY_TO_APPLY" }],
        fee_deadlines: [],
        upcoming_examinations: [],
        upcoming_interviews: [],
        corrigenda_updates: [],
        applications_requiring_action: [],
        eligibility_changes: [],
        source_monitoring_issues: [],
      },
    };
    vi.mocked(careerosApi.getTodayDigest).mockResolvedValue(digest);
    vi.mocked(careerosApi.getDigestHistory).mockResolvedValue({ items: [digest], total: 1, limit: 30, offset: 0 });

    render(<DigestPage />);
    await waitFor(() => expect(screen.getByText("UPSC CDS")).toBeTruthy());
    expect(screen.getByText(/Daily Career Digest · 2026-12-26/i)).toBeTruthy();
  });
});

