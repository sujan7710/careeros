import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CareerInsightsPage } from "./CareerInsightsPage";
import { careerosApi } from "../services/api";

vi.mock("../services/api", async () => {
  const actual = await vi.importActual<typeof import("../services/api")>("../services/api");
  return {
    ...actual,
    careerosApi: {
      ...actual.careerosApi,
      getCareerDashboard: vi.fn(),
      recalculateMatches: vi.fn(),
      generateRecommendations: vi.fn(),
      submitRecommendationFeedback: vi.fn(),
      dismissRecommendation: vi.fn(),
      actionRecommendation: vi.fn(),
    },
  };
});

describe("CareerInsightsPage (Milestone 7)", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => cleanup());

  it("renders real dashboard data, charts, match explanations, and feedback", async () => {
    vi.mocked(careerosApi.getCareerDashboard).mockResolvedValue({
      opportunity_intelligence: {
        total_active_opportunities: 12,
        government_opportunities: 10,
        private_opportunities: 2,
        newly_discovered_7d: 5,
        high_relevance_matches: 1,
      },
      match_analytics: {
        total_matches: 2,
        high_relevance_count: 1,
        stale_count: 0,
        score_distribution: { "80_100": 1, "60_79": 1, "40_59": 0, "0_39": 0, unknown: 0 },
        eligibility_breakdown: { UNKNOWN: 1, INELIGIBLE: 1 },
        scoring_version: "1.0.0",
        top_matches: [
          {
            opportunity_id: "opp-1",
            title: "Backend Python Engineer",
            organization: "Acme",
            pipeline: "PRIVATE",
            match_score: "88.50",
            coverage_pct: "100.00",
            eligibility_status: "INELIGIBLE",
            unknown_factors: [],
            scoring_version: "1.0.0",
          },
        ],
      },
      skill_intelligence: {
        sample_size: 12,
        opportunities_with_parseable_skills: 5,
        insufficient_data: false,
        note: "Based on 5 unique opportunities.",
        candidate_confirmed_skill_count: 2,
        candidate_demand_coverage_pct: 50,
        top_skills: [
          {
            skill: "Python",
            total_mentions: 4,
            required_count: 3,
            preferred_count: 1,
            share_of_parsed_opps_pct: 80,
            candidate_has_confirmed: true,
          },
        ],
        recommended_skills: [],
      },
      application_analytics: {
        overview: { total_applications: 2, unique_linked_opportunities: 1, manual_applications: 1, status_distribution: { SUBMITTED: 1, INTERESTED: 1 } },
        funnel: {
          total_applications: 2,
          stages: [
            { stage: "SAVED_OR_INTERESTED", count: 2, conversion_from_prev_pct: 100 },
            { stage: "APPLIED", count: 1, conversion_from_prev_pct: 50 },
          ],
          transition_history_records: 3,
          note: "Derived from persisted history.",
        },
        activity: { weekly: [], monthly: [] },
      },
      priority_intelligence: {
        reference_date_ist: "2026-12-26",
        timezone: "Asia/Kolkata",
        counts_by_urgency: { CRITICAL: 1, HIGH: 0, MEDIUM: 0, LOW: 0, EXPIRED: 0 },
        items: [
          {
            source: "APPLICATION",
            entity_id: "app-1",
            title: "TNPSC Group II",
            organization: "TNPSC",
            date_kind: "APPLICATION_DEADLINE",
            date: "2026-12-27",
            days_remaining: 1,
            urgency: "CRITICAL",
            verification_status: "USER_TRACKED",
          },
        ],
      },
      recommendations: [
        {
          id: "rec-1",
          rec_type: "SKILL_IMPROVEMENT",
          status: "NEW",
          priority: "MEDIUM",
          title: "Learn Kubernetes",
          description: "Appears in 3 roles",
          reason: "Missing from confirmed skills",
          evidence_json: {},
          opportunity_id: null,
          related_skill: "Kubernetes",
          feedback_type: null,
          created_at: "2026-12-26T00:00:00Z",
        },
      ],
    });
    vi.mocked(careerosApi.submitRecommendationFeedback).mockResolvedValue({});

    render(<CareerInsightsPage />);
    await waitFor(() => expect(screen.getByText("Backend Python Engineer")).toBeTruthy());
    expect(screen.getByText("88.50%")).toBeTruthy();
    expect(screen.getByText("INELIGIBLE")).toBeTruthy(); // Separate from score!
    expect(screen.getByText("CRITICAL")).toBeTruthy();
    expect(screen.getByText("Learn Kubernetes")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Useful: Learn Kubernetes/i }));
    await waitFor(() =>
      expect(careerosApi.submitRecommendationFeedback).toHaveBeenCalledWith("rec-1", "USEFUL")
    );
  });

  it("shows error banner when dashboard fetch fails", async () => {
    vi.mocked(careerosApi.getCareerDashboard).mockRejectedValueOnce(new Error("Analytics offline"));
    render(<CareerInsightsPage />);
    await waitFor(() => expect(screen.getByText(/Analytics offline/i)).toBeTruthy());
  });
});

