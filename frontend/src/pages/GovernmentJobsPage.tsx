import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileCheck2,
  Landmark,
  ShieldAlert,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type {
  EligibilityEvaluation,
  EligibilityStatus,
  FieldVerificationStatus,
  GovernmentNoticeDetail,
  GovernmentNoticeSummary,
  OpportunityCategory,
  RecruitmentFieldEvidence,
} from "../types/api";
import { CATEGORY_LABELS, GOV_CATEGORIES, formatEnumLabel, formatToIST } from "../utils/format";

const VERIFICATION_TONE: Record<FieldVerificationStatus, BadgeTone> = {
  VERIFIED: "green",
  UNVERIFIED: "amber",
  UNKNOWN: "slate",
  CONFLICTING: "red",
  OCR_REQUIRED: "amber",
};

// NEVER display UNKNOWN or NEEDS_REVIEW as a green success state.
const ELIGIBILITY_TONE: Record<EligibilityStatus, BadgeTone> = {
  ELIGIBLE: "green",
  INELIGIBLE: "red",
  UNKNOWN: "slate",
  NEEDS_REVIEW: "amber",
};

const ELIGIBILITY_LABEL: Record<EligibilityStatus, string> = {
  ELIGIBLE: "ELIGIBLE",
  INELIGIBLE: "INELIGIBLE",
  UNKNOWN: "UNKNOWN",
  NEEDS_REVIEW: "NEEDS REVIEW",
};

export function GovernmentJobsPage() {
  const [selectedCategory, setSelectedCategory] = useState<OpportunityCategory | "ALL">("ALL");
  const [items, setItems] = useState<GovernmentNoticeSummary[]>([]);
  const [latestEvalByNotice, setLatestEvalByNotice] = useState<
    Record<string, EligibilityEvaluation | undefined>
  >({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [activeDetail, setActiveDetail] = useState<GovernmentNoticeDetail | null>(null);
  const [activeEvidence, setActiveEvidence] = useState<RecruitmentFieldEvidence[]>([]);
  const [evaluations, setEvaluations] = useState<EligibilityEvaluation[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  const loadGovtNotices = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await careerosApi.getGovernmentNotices({
        category: selectedCategory === "ALL" ? undefined : selectedCategory,
        limit: 50,
      });
      setItems(res.items);
      const evalMap: Record<string, EligibilityEvaluation | undefined> = {};
      await Promise.all(
        res.items.map(async (n) => {
          try {
            const evRes = await careerosApi.getOpportunityEvaluations(n.id);
            evalMap[n.id] = evRes.items[0];
          } catch {
            evalMap[n.id] = undefined;
          }
        })
      );
      setLatestEvalByNotice(evalMap);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load government notices.");
    } finally {
      setLoading(false);
    }
  }, [selectedCategory]);

  useEffect(() => {
    void loadGovtNotices();
  }, [loadGovtNotices]);

  const openDetail = async (id: string) => {
    setDetailLoading(true);
    setError(null);
    try {
      const [detail, evidence, evalRes] = await Promise.all([
        careerosApi.getGovernmentNoticeDetail(id),
        careerosApi.getGovernmentNoticeEvidence(id),
        careerosApi.getOpportunityEvaluations(id),
      ]);
      setActiveDetail(detail);
      setActiveEvidence(evidence);
      setEvaluations(evalRes.items);
      setLatestEvalByNotice((prev) => ({ ...prev, [id]: evalRes.items[0] }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load notice details.");
    } finally {
      setDetailLoading(false);
    }
  };

  const runEvaluation = async (noticeId: string, postId?: string | null) => {
    setActionBusy(true);
    setError(null);
    try {
      await careerosApi.evaluateEligibility({
        opportunity_id: noticeId,
        recruitment_post_id: postId ?? null,
      });
      await openDetail(noticeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Eligibility evaluation failed.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleVerify = async (noticeId: string, evidenceId: string) => {
    setActionBusy(true);
    setError(null);
    try {
      await careerosApi.verifyEvidence(noticeId, evidenceId, {
        new_status: "VERIFIED",
        reviewer_notes: "Verified against official source document via UI.",
      });
      await openDetail(noticeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleResolveConflict = async (noticeId: string, evidenceId: string) => {
    const explanation = window.prompt(
      "Provide explicit justification for selecting this official evidence value:"
    );
    if (!explanation || explanation.trim().length < 5) return;
    setActionBusy(true);
    setError(null);
    try {
      await careerosApi.resolveEvidenceConflict(noticeId, evidenceId, {
        resolution_explanation: explanation.trim(),
      });
      await openDetail(noticeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Conflict resolution failed.");
    } finally {
      setActionBusy(false);
    }
  };

  const latestEval = evaluations[0];

  return (
    <div className="space-y-5">
      {/* Category Pills */}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setSelectedCategory("ALL")}
          className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
            selectedCategory === "ALL"
              ? "border-slate-900 bg-slate-900 text-white"
              : "border-border bg-surface text-slate-600 hover:bg-surface-muted"
          }`}
        >
          All Government
        </button>
        {GOV_CATEGORIES.map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setSelectedCategory(cat)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              selectedCategory === cat
                ? "border-brand bg-brand-soft text-brand-text"
                : "border-border bg-surface text-slate-600 hover:bg-surface-muted"
            }`}
          >
            {CATEGORY_LABELS[cat]}
          </button>
        ))}
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadGovtNotices()} />}

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Government Recruitment Notices &amp; Eligibility
            </h2>
            <p className="text-xs text-slate-500">
              Deterministic rule checks backed by verifiable official evidence (zero LLM guessing)
            </p>
          </div>
          <Badge tone="blue">India · Tamil Nadu</Badge>
        </div>

        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-12 w-full" />
            <SkeletonBlock className="h-12 w-full" />
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={Landmark}
            title="No government notices ingested yet"
            description="Official Banking, SSC, PSU, Railways, TNPSC, UPSC, and Central Government recruitment notifications will appear here with verification status, post-level eligibility evaluations, and corrigendum history once verified sources are enabled."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">Recruitment Notice</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Deadline</th>
                  <th className="px-4 py-3 text-center">Posts</th>
                  <th className="px-4 py-3">Evidence</th>
                  <th className="px-4 py-3">Eligibility</th>
                  <th className="px-4 py-3">Corrigendum</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((notice) => {
                  const ev = latestEvalByNotice[notice.id];
                  return (
                    <tr key={notice.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3.5">
                        <div className="font-medium text-slate-900">{notice.title}</div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {notice.organization}
                          {notice.advertisement_number ? ` · Advt ${notice.advertisement_number}` : ""}
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        <Badge tone="blue">{CATEGORY_LABELS[notice.category]}</Badge>
                      </td>
                      <td className="px-4 py-3.5 text-slate-700">
                        <div className="space-y-1">
                          {notice.status === "EXPIRED" ? (
                            <Badge tone="red">EXPIRED</Badge>
                          ) : notice.status === "CANCELLED" ? (
                            <Badge tone="red">CANCELLED</Badge>
                          ) : notice.status === "UNKNOWN" || !notice.application_deadline ? (
                            <Badge tone="amber">DEADLINE UNKNOWN</Badge>
                          ) : (
                            <Badge tone="green">OPEN</Badge>
                          )}
                          {notice.application_deadline && (
                            <div className="text-[11px] text-slate-500">
                              {notice.application_deadline}
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-center tabular-nums text-slate-700">
                        {notice.posts_count}
                      </td>
                      <td className="px-4 py-3.5">
                        <Badge tone={VERIFICATION_TONE[notice.verification_status]}>
                          {formatEnumLabel(notice.verification_status)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3.5">
                        {ev ? (
                          <Badge tone={ELIGIBILITY_TONE[ev.overall_status]}>
                            {ELIGIBILITY_LABEL[ev.overall_status]}
                          </Badge>
                        ) : (
                          <Badge tone="slate">UNKNOWN</Badge>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        {notice.has_corrigendum ? (
                          <Badge tone="amber">Corrigendum</Badge>
                        ) : (
                          <span className="text-slate-400">None</span>
                        )}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <div className="inline-flex items-center gap-3">
                          <button
                            type="button"
                            onClick={() => void openDetail(notice.id)}
                            className="inline-flex items-center gap-1 font-medium text-slate-700 hover:text-slate-900"
                          >
                            <FileCheck2 className="h-3.5 w-3.5" />
                            Review
                          </button>
                          <a
                            href={notice.source_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 font-medium text-brand hover:text-brand-hover"
                          >
                            Official
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Notice Detail: Eligibility, Posts, Evidence Review & History */}
      {(detailLoading || activeDetail) && (
        <Card className="space-y-5 p-5">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                {detailLoading ? "Loading notice..." : activeDetail?.title}
              </h3>
              {activeDetail && (
                <p className="mt-0.5 text-xs text-slate-500">
                  {activeDetail.organization} · v{activeDetail.version_number} ·{" "}
                  {activeDetail.evidence_count} evidence record(s) · Authenticated reviewer session
                </p>
              )}
            </div>
            <div className="flex items-center gap-2">
              {activeDetail && (
                <button
                  type="button"
                  disabled={actionBusy}
                  onClick={() => void runEvaluation(activeDetail.id)}
                  className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {actionBusy ? "Working..." : "Evaluate Eligibility"}
                </button>
              )}
              <button
                type="button"
                onClick={() => setActiveDetail(null)}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
                aria-label="Close detail panel"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {detailLoading ? (
            <div className="space-y-2">
              <SkeletonBlock className="h-8 w-full" />
              <SkeletonBlock className="h-8 w-full" />
            </div>
          ) : (
            <>
              {/* Post-level quick evaluate */}
              {activeDetail && activeDetail.posts.length > 0 && (
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold text-slate-800">Posts in Advertisement</h4>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {activeDetail.posts.map((post) => (
                      <div
                        key={post.id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface-subtle p-3 text-xs"
                      >
                        <div>
                          <div className="font-medium text-slate-900">{post.post_name}</div>
                          <div className="text-[11px] text-slate-500">
                            {post.pay_level || "Pay not disclosed"} · Vacancies:{" "}
                            {post.vacancies_count ?? "Unknown"}
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => void runEvaluation(activeDetail.id, post.id)}
                          className="shrink-0 rounded-md border border-border bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Evaluate Post
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Latest Eligibility Checks */}
              {latestEval && (
                <div className="space-y-3 rounded-xl border border-border bg-surface-subtle/60 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        Latest Evaluation Result:
                      </span>
                      <Badge tone={ELIGIBILITY_TONE[latestEval.overall_status]}>
                        {ELIGIBILITY_LABEL[latestEval.overall_status]}
                      </Badge>
                    </div>
                    <span className="text-[11px] text-slate-500">
                      Profile v{latestEval.profile_version_number} · Engine v
                      {latestEval.rules_engine_version} · {formatToIST(latestEval.evaluated_at)}
                    </span>
                  </div>

                  {latestEval.conflicting_fields_json.length > 0 && (
                    <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                      <span>
                        Conflicting official evidence:{" "}
                        <strong>{latestEval.conflicting_fields_json.join(", ")}</strong>. Resolve
                        explicitly below before trusting eligibility.
                      </span>
                    </div>
                  )}

                  {latestEval.unknown_fields_json.length > 0 && (
                    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                      <span>
                        Unknown fields: <strong>{latestEval.unknown_fields_json.join(", ")}</strong>
                        . Missing data is never treated as eligible.
                      </span>
                    </div>
                  )}

                  <div className="overflow-x-auto rounded-lg border border-border bg-white">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-surface-subtle text-[11px] uppercase text-slate-500">
                        <tr>
                          <th className="px-3 py-2">Rule Field</th>
                          <th className="px-3 py-2">Result</th>
                          <th className="px-3 py-2">Evidence</th>
                          <th className="px-3 py-2">Explanation</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {latestEval.checks.map((chk) => (
                          <tr key={chk.id}>
                            <td className="px-3 py-2 font-mono text-[11px] text-slate-700">
                              {chk.field_name}
                            </td>
                            <td className="px-3 py-2">
                              <Badge tone={ELIGIBILITY_TONE[chk.status]}>
                                {ELIGIBILITY_LABEL[chk.status]}
                              </Badge>
                            </td>
                            <td className="px-3 py-2">
                              <Badge tone={VERIFICATION_TONE[chk.verification_status]}>
                                {chk.verification_status}
                              </Badge>
                            </td>
                            <td className="px-3 py-2 text-slate-600">{chk.reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Evidence Verification & Conflict Resolution Table */}
              <div className="space-y-2">
                <h4 className="text-xs font-semibold text-slate-800">
                  Field Evidence &amp; Verification Review
                </h4>
                {activeEvidence.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    No field-level evidence records attached yet.
                  </p>
                ) : (
                  <div className="overflow-x-auto rounded-lg border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase text-slate-500">
                        <tr>
                          <th className="px-3 py-2">Field</th>
                          <th className="px-3 py-2">Value</th>
                          <th className="px-3 py-2">Status</th>
                          <th className="px-3 py-2">Page</th>
                          <th className="px-3 py-2">Supporting Excerpt</th>
                          <th className="px-3 py-2 text-right">Review</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {activeEvidence.map((ev) => (
                          <tr key={ev.id}>
                            <td className="px-3 py-2 font-mono text-[11px] text-slate-700">
                              {ev.field_name}
                            </td>
                            <td className="px-3 py-2 font-medium text-slate-900">
                              {ev.extracted_value_text || "—"}
                            </td>
                            <td className="px-3 py-2">
                              <Badge tone={VERIFICATION_TONE[ev.verification_status]}>
                                {ev.verification_status}
                              </Badge>
                            </td>
                            <td className="px-3 py-2 text-slate-600">{ev.page_number ?? "—"}</td>
                            <td className="max-w-sm px-3 py-2 text-[11px] text-slate-600">
                              {ev.evidence_text}
                            </td>
                            <td className="px-3 py-2 text-right">
                              {activeDetail && ev.verification_status === "CONFLICTING" ? (
                                <button
                                  type="button"
                                  disabled={actionBusy}
                                  onClick={() => void handleResolveConflict(activeDetail.id, ev.id)}
                                  className="rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                                >
                                  Resolve
                                </button>
                              ) : activeDetail && ev.verification_status !== "VERIFIED" ? (
                                <button
                                  type="button"
                                  disabled={actionBusy}
                                  onClick={() => void handleVerify(activeDetail.id, ev.id)}
                                  className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100"
                                >
                                  <CheckCircle2 className="h-3 w-3" />
                                  Verify
                                </button>
                              ) : (
                                <span className="text-[11px] text-emerald-600">Verified</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Historical Evaluations */}
              {evaluations.length > 1 && (
                <div className="space-y-2 border-t border-border pt-3">
                  <h4 className="text-xs font-semibold text-slate-800">
                    Historical Evaluations ({evaluations.length})
                  </h4>
                  <div className="space-y-1.5">
                    {evaluations.map((ev) => (
                      <div
                        key={ev.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-[11px]"
                      >
                        <div className="flex items-center gap-2">
                          <Badge tone={ELIGIBILITY_TONE[ev.overall_status]}>
                            {ELIGIBILITY_LABEL[ev.overall_status]}
                          </Badge>
                          <span className="text-slate-600">
                            Profile v{ev.profile_version_number}
                          </span>
                        </div>
                        <span className="text-slate-500">{formatToIST(ev.evaluated_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </Card>
      )}
    </div>
  );
}
