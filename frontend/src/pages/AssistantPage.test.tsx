import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AssistantPage } from "./AssistantPage";
import { careerosApi } from "../services/api";

vi.mock("../services/api", async () => {
  const actual = await vi.importActual<typeof import("../services/api")>("../services/api");
  return {
    ...actual,
    careerosApi: {
      ...actual.careerosApi,
      getAssistantConversations: vi.fn(),
      getAssistantConversation: vi.fn(),
      createAssistantConversation: vi.fn(),
      deleteAssistantConversation: vi.fn(),
      sendAssistantMessage: vi.fn(),
      approveAssistantAction: vi.fn(),
      rejectAssistantAction: vi.fn(),
      reindexAssistantKnowledge: vi.fn(),
    },
  };
});

describe("AssistantPage (Milestone 6)", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => cleanup());

  it("creates conversation, sends message, renders citations/tools, and handles approval", async () => {
    const conv = {
      id: "conv-1",
      title: "TNPSC Prep",
      summary_text: null,
      message_count: 2,
      created_at: "2026-12-26T00:00:00Z",
      updated_at: "2026-12-26T00:00:00Z",
    };
    const detail = {
      ...conv,
      messages: [
        {
          id: "m-1",
          conversation_id: "conv-1",
          role: "USER" as const,
          content: "Explain TNPSC notice",
          intent: "GOVERNMENT_RECRUITMENT",
          agent_run_id: "run-1",
          citations_json: [],
          tool_trace_json: [],
          structured_data_json: {},
          error_message: null,
          is_llm_generated: false,
          model_provider: null,
          model_name: null,
          created_at: "2026-12-26T00:00:00Z",
        },
        {
          id: "m-2",
          conversation_id: "conv-1",
          role: "ASSISTANT" as const,
          content: "Here is the verified summary with source references.",
          intent: "GOVERNMENT_RECRUITMENT",
          agent_run_id: "run-1",
          citations_json: [
            {
              chunk_id: "ch-1",
              knowledge_type: "GOVERNMENT_NOTICE",
              title: "TNPSC Group II Notice",
              excerpt: "Official notice excerpt",
              score: 0.91,
              verification_status: "UNVERIFIED" as const,
              opportunity_id: "opp-1",
              recruitment_post_id: null,
              document_id: null,
              source_url: "https://tnpsc.gov.in/notice.pdf",
              page_number: 2,
              version_info: "v1",
            },
          ],
          tool_trace_json: [{ tool: "get_recruitment_notice", ok: true, error: null }],
          structured_data_json: {},
          error_message: null,
          is_llm_generated: false,
          model_provider: "none",
          model_name: "deterministic-fallback",
          created_at: "2026-12-26T00:00:01Z",
        },
      ],
      approvals: [
        {
          id: "ap-1",
          conversation_id: "conv-1",
          message_id: "m-2",
          action_type: "CREATE_APPLICATION",
          action_summary: "Create tracked application 'TNPSC Group II'",
          payload_json: {},
          payload_hash: "hash",
          status: "PENDING" as const,
          expires_at: "2026-12-26T01:00:00Z",
          decided_at: null,
          executed_at: null,
          execution_result_json: null,
          created_at: "2026-12-26T00:00:01Z",
        },
      ],
    };

    vi.mocked(careerosApi.getAssistantConversations).mockResolvedValue({ items: [conv], total: 1, limit: 50, offset: 0 });
    vi.mocked(careerosApi.getAssistantConversation).mockResolvedValue(detail);
    vi.mocked(careerosApi.sendAssistantMessage).mockResolvedValue({
      message: detail.messages[1],
      approval_request: null,
    });
    vi.mocked(careerosApi.approveAssistantAction).mockResolvedValue({
      ...detail.approvals[0],
      status: "EXECUTED",
    });

    render(<AssistantPage />);
    await waitFor(() => expect(screen.getByText("TNPSC Group II Notice")).toBeTruthy());
    expect(screen.getByText("UNVERIFIED")).toBeTruthy();
    expect(screen.getByText("get_recruitment_notice")).toBeTruthy();
    expect(screen.getByText(/Deterministic fallback \(no LLM\)/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /^Approve$/i }));
    await waitFor(() => expect(careerosApi.approveAssistantAction).toHaveBeenCalledWith("ap-1"));

    fireEvent.change(screen.getByPlaceholderText(/Ask about jobs/i), {
      target: { value: "Show deadlines" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Send/i }));
    await waitFor(() => expect(careerosApi.sendAssistantMessage).toHaveBeenCalledWith("conv-1", "Show deadlines"));
  });

  it("shows error banner with retry when sending fails", async () => {
    vi.mocked(careerosApi.getAssistantConversations).mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 });
    vi.mocked(careerosApi.createAssistantConversation).mockResolvedValue({
      id: "conv-new",
      title: "New Career Chat",
      summary_text: null,
      message_count: 0,
      created_at: "2026-12-26T00:00:00Z",
      updated_at: "2026-12-26T00:00:00Z",
    });
    vi.mocked(careerosApi.sendAssistantMessage).mockRejectedValueOnce(new Error("Rate limit exceeded"));

    render(<AssistantPage />);
    await waitFor(() => expect(screen.getByText(/Ask CAREEROS Assistant/i)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /What skills am I missing/i }));
    await waitFor(() => expect(screen.getByText(/Rate limit exceeded/i)).toBeTruthy());
  });
});

