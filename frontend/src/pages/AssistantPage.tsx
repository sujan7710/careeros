import {
  Bot,
  CheckCircle2,
  Database,
  ExternalLink,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Trash2,
  User as UserIcon,
  Wrench,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type {
  AssistantApprovalItem,
  AssistantConversationDetail,
  AssistantConversationSummary,
  FieldVerificationStatus,
} from "../types/api";
import { formatToIST } from "../utils/format";

const EXAMPLE_PROMPTS = [
  "Find government jobs matching my degree",
  "Analyze my resume and confirmed skills",
  "What skills am I missing?",
  "Show my applications with deadlines this week",
  "Explain recent TNPSC recruitment notifications",
];

const VERIFICATION_TONE: Record<FieldVerificationStatus, BadgeTone> = {
  VERIFIED: "green",
  UNVERIFIED: "amber",
  UNKNOWN: "slate",
  CONFLICTING: "red",
  OCR_REQUIRED: "amber",
};

const APPROVAL_TONE: Record<string, BadgeTone> = {
  PENDING: "amber",
  APPROVED: "blue",
  EXECUTED: "green",
  REJECTED: "slate",
  EXPIRED: "red",
  FAILED: "red",
};

export function AssistantPage() {
  const [conversations, setConversations] = useState<AssistantConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AssistantConversationDetail | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [sending, setSending] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [input, setInput] = useState("");
  const [lastFailedPrompt, setLastFailedPrompt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadList = useCallback(async (preferredId?: string) => {
    setLoadingList(true);
    setError(null);
    try {
      const res = await careerosApi.getAssistantConversations();
      setConversations(res.items);
      const next =
        preferredId && res.items.some((c) => c.id === preferredId)
          ? preferredId
          : activeId && res.items.some((c) => c.id === activeId)
          ? activeId
          : res.items[0]?.id ?? null;
      setActiveId(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load conversations.");
    } finally {
      setLoadingList(false);
    }
  }, [activeId]);

  useEffect(() => {
    void loadList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadDetail = useCallback(async (convId: string) => {
    try {
      const d = await careerosApi.getAssistantConversation(convId);
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load conversation.");
    }
  }, []);

  useEffect(() => {
    if (activeId) {
      void loadDetail(activeId);
    } else {
      setDetail(null);
    }
  }, [activeId, loadDetail]);

  const handleNewConversation = async () => {
    setError(null);
    try {
      const conv = await careerosApi.createAssistantConversation();
      await loadList(conv.id);
      setDetail({ ...conv, messages: [], approvals: [] });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create conversation.");
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await careerosApi.deleteAssistantConversation(id);
      setActiveId((prev) => (prev === id ? null : prev));
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete conversation.");
    }
  };

  const handleSend = async (promptText: string) => {
    const trimmed = promptText.trim();
    if (!trimmed) return;
    setSending(true);
    setError(null);
    setLastFailedPrompt(null);
    try {
      let targetId = activeId;
      if (!targetId) {
        const conv = await careerosApi.createAssistantConversation();
        targetId = conv.id;
        setActiveId(conv.id);
      }
      await careerosApi.sendAssistantMessage(targetId, trimmed);
      setInput("");
      await loadDetail(targetId);
      await loadList(targetId);
    } catch (err) {
      setLastFailedPrompt(trimmed);
      setError(err instanceof Error ? err.message : "Message failed.");
    } finally {
      setSending(false);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void handleSend(input);
  };

  const handleApproval = async (approval: AssistantApprovalItem, approve: boolean) => {
    setError(null);
    setNotice(null);
    try {
      const updated = approve
        ? await careerosApi.approveAssistantAction(approval.id)
        : await careerosApi.rejectAssistantAction(approval.id);
      setNotice(`Action ${updated.status.toLowerCase()}: ${updated.action_summary}`);
      if (activeId) await loadDetail(activeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval update failed.");
    }
  };

  const handleReindex = async () => {
    setReindexing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await careerosApi.reindexAssistantKnowledge();
      setNotice(
        `RAG index updated: ${res.public_indexed} public + ${res.private_indexed} private chunks (${res.skipped_ocr_required} OCR_REQUIRED skipped).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Knowledge reindex failed.");
    } finally {
      setReindexing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface px-4 py-3 shadow-card">
        <div className="flex items-start gap-2.5 text-xs text-slate-600">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <span>
            <span className="font-semibold text-slate-900">Evidence-grounded assistant:</span>{" "}
            Formal eligibility uses the deterministic engine, unverified data stays labelled, and
            state-changing actions always require explicit approval.
          </span>
        </div>
        <button
          type="button"
          disabled={reindexing}
          onClick={() => void handleReindex()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-surface-muted disabled:opacity-60"
        >
          <Database className={`h-3.5 w-3.5 ${reindexing ? "animate-pulse" : ""}`} />
          {reindexing ? "Reindexing..." : "Reindex Knowledge"}
        </button>
      </div>

      {error && (
        <ErrorBanner
          message={error}
          onRetry={lastFailedPrompt ? () => void handleSend(lastFailedPrompt) : undefined}
        />
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Conversation History Sidebar */}
        <Card className="flex flex-col p-3 lg:col-span-3">
          <button
            type="button"
            onClick={() => void handleNewConversation()}
            className="mb-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800"
          >
            <Plus className="h-3.5 w-3.5" />
            New Conversation
          </button>

          {loadingList ? (
            <div className="space-y-2">
              <SkeletonBlock className="h-9 w-full" />
              <SkeletonBlock className="h-9 w-full" />
            </div>
          ) : conversations.length === 0 ? (
            <p className="px-2 py-4 text-center text-xs text-slate-400">
              No conversations yet. Start a chat or click an example prompt.
            </p>
          ) : (
            <div className="space-y-1 overflow-y-auto">
              {conversations.map((c) => (
                <div
                  key={c.id}
                  className={`flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs ${
                    activeId === c.id
                      ? "bg-brand-soft text-brand-text"
                      : "text-slate-700 hover:bg-surface-subtle"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setActiveId(c.id)}
                    className="min-w-0 flex-1 truncate text-left font-medium"
                  >
                    {c.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDelete(c.id)}
                    className="shrink-0 text-slate-400 hover:text-rose-600"
                    aria-label={`Delete conversation ${c.title}`}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* Main Chat Area */}
        <Card className="flex min-h-[540px] flex-col lg:col-span-9">
          <div className="flex-1 space-y-4 overflow-y-auto p-5">
            {!detail || detail.messages.length === 0 ? (
              <div className="space-y-4 py-8 text-center">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-brand-soft text-brand">
                  <Bot className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">Ask CAREEROS Assistant</h2>
                  <p className="mt-1 text-xs text-slate-500">
                    Grounded in your profile, resumes, applications, alerts, and official recruitment records.
                  </p>
                </div>
                <div className="mx-auto flex max-w-2xl flex-wrap justify-center gap-2">
                  {EXAMPLE_PROMPTS.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => void handleSend(p)}
                      className="rounded-full border border-border bg-surface-subtle px-3 py-1.5 text-xs text-slate-700 hover:border-brand hover:text-brand"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              detail.messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex gap-3 ${m.role === "USER" ? "justify-end" : "justify-start"}`}
                >
                  {m.role !== "USER" && (
                    <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-white">
                      <Bot className="h-3.5 w-3.5" />
                    </div>
                  )}
                  <div
                    className={`max-w-[85%] space-y-2 rounded-xl px-4 py-3 text-xs ${
                      m.role === "USER"
                        ? "bg-slate-900 text-white"
                        : "border border-border bg-surface-subtle/60 text-slate-800"
                    }`}
                  >
                    <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>

                    {/* Tool Activity & Model Metadata */}
                    {m.role === "ASSISTANT" && (
                      <div className="flex flex-wrap items-center gap-1.5 border-t border-border/70 pt-2">
                        {m.intent && <Badge tone="neutral">{m.intent}</Badge>}
                        <Badge tone={m.is_llm_generated ? "blue" : "slate"}>
                          {m.is_llm_generated
                            ? `${m.model_provider}/${m.model_name}`
                            : "Deterministic fallback (no LLM)"}
                        </Badge>
                        {m.tool_trace_json.map((t, i) => (
                          <span
                            key={`${t.tool}-${i}`}
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              t.ok ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
                            }`}
                          >
                            <Wrench className="h-2.5 w-2.5" />
                            {t.tool}
                          </span>
                        ))}
                      </div>
                    )}

                    {/* Citations */}
                    {m.citations_json.length > 0 && (
                      <div className="space-y-1.5 pt-1">
                        <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                          Source Citations
                        </div>
                        {m.citations_json.map((c) => (
                          <div
                            key={c.chunk_id}
                            className="rounded-lg border border-border bg-surface p-2 text-[11px]"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-medium text-slate-900">{c.title}</span>
                              <div className="flex items-center gap-1.5">
                                <Badge tone={VERIFICATION_TONE[c.verification_status] || "slate"}>
                                  {c.verification_status}
                                </Badge>
                                {c.source_url && (
                                  <a
                                    href={c.source_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center gap-0.5 text-brand hover:underline"
                                  >
                                    Source
                                    <ExternalLink className="h-2.5 w-2.5" />
                                  </a>
                                )}
                              </div>
                            </div>
                            <p className="mt-1 line-clamp-2 text-slate-600">{c.excerpt}</p>
                            {c.page_number ? (
                              <span className="text-[10px] text-slate-400">Page {c.page_number}</span>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}

                    <div
                      className={`text-[10px] ${
                        m.role === "USER" ? "text-slate-300" : "text-slate-400"
                      }`}
                    >
                      {formatToIST(m.created_at)}
                    </div>
                  </div>
                  {m.role === "USER" && (
                    <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-brand-soft text-brand">
                      <UserIcon className="h-3.5 w-3.5" />
                    </div>
                  )}
                </div>
              ))
            )}

            {/* Approval Cards */}
            {(detail?.approvals?.length ?? 0) > 0 && (
              <div className="space-y-2 border-t border-border pt-3">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  Approval Requests
                </div>
                {detail?.approvals.map((ap) => (
                  <div
                    key={ap.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">{ap.action_summary}</span>
                        <Badge tone={APPROVAL_TONE[ap.status] || "slate"}>{ap.status}</Badge>
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-600">
                        {ap.action_type} · Expires {formatToIST(ap.expires_at)}
                      </div>
                    </div>
                    {ap.status === "PENDING" && (
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void handleApproval(ap, true)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleApproval(ap, false)}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {sending && (
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                Running LangGraph workflow &amp; querying CAREEROS tools...
              </div>
            )}
          </div>

          <form onSubmit={onSubmit} className="flex gap-2 border-t border-border p-3">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={sending}
              placeholder="Ask about jobs, TNPSC notices, eligibility, resume gaps, or deadlines..."
              className="flex-1 rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-brand focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              Send
            </button>
          </form>
        </Card>
      </div>
    </div>
  );
}

