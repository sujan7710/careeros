import {
  BarChart3,
  Check,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type { CareerDashboardData } from "../types/api";

const URGENCY_TONE: Record<string, BadgeTone> = {
  CRITICAL: "red",
  HIGH: "amber",
  MEDIUM: "blue",
  LOW: "slate",
  EXPIRED: "slate",
};

const ELIG_TONE: Record<string, BadgeTone> = {
  ELIGIBLE: "green",
  INELIGIBLE: "red",
  NEEDS_REVIEW: "amber",
  UNKNOWN: "slate",
};

const PRIORITY_TONE: Record<string, BadgeTone> = {
  URGENT: "red",
  HIGH: "amber",
  MEDIUM: "blue",
  LOW: "slate",
};

export function CareerInsightsPage() {
  const [data, setData] = useState<CareerDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await careerosApi.getCareerDashboard();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load career insights.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRecalculate = async () => {
    setRefreshing(true);
    setError(null);
    setNotice(null);
    try {
      const m = await careerosApi.recalculateMatches(false);
      const r = await careerosApi.generateRecommendations();
      setNotice(
        `Updated ${m.calculated} match(es) (v${m.scoring_version}) and created ${r.created} new recommendation(s).`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Refresh failed.");
    } finally {
      setRefreshing(false);
    }
  };

  const handleRecAction = async (id: string, kind: "view" | "dismiss" | "action") => {
    setError(null);
    try {
      if (kind === "view") await careerosApi.markRecommendationViewed(id);
      if (kind === "dismiss") await careerosApi.dismissRecommendation(id);
      if (kind === "action") await careerosApi.actionRecommendation(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed.");
    }
  };

  const handleFeedback = async (id: string, fbType: string) => {
    setError(null);
    try {
      await careerosApi.submitRecommendationFeedback(id, fbType);
      setNotice(`Feedback recorded: ${fbType}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Feedback submission failed.");
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <SkeletonBlock className="h-24 w-full" />
        <SkeletonBlock className="h-48 w-full" />
      </div>
    );
  }

  const oi = data?.opportunity_intelligence;
  const ma = data?.match_analytics;
  const si = data?.skill_intelligence;
  const aa = data?.application_analytics;
  const pi = data?.priority_intelligence;
  const recs = data?.recommendations ?? [];

  const maxBucket = Math.max(1, ...Object.values(ma?.score_distribution ?? { a: 0 }));
  const maxFunnel = Math.max(1, aa?.funnel.total_applications ?? 1);
  const maxSkill = Math.max(1, ...(si?.top_skills.map((s) => s.total_mentions) ?? [1]));

  return (
    <div className="space-y-5">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface px-5 py-4 shadow-card">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-soft text-brand">
            <BarChart3 className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Career Insights &amp; Analytics</h2>
            <p className="text-xs text-slate-500">
              Deterministic scoring v{ma?.scoring_version ?? "1.0.0"} · Relevance kept strictly separate from hard eligibility
            </p>
          </div>
        </div>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void handleRecalculate()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          Recalculate Matches &amp; Recs
        </button>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void load()} />}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      {/* A. Opportunity Intelligence KPIs */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <KpiCard label="Active Opportunities" value={oi?.total_active_opportunities ?? 0} />
        <KpiCard label="Government" value={oi?.government_opportunities ?? 0} />
        <KpiCard label="Private" value={oi?.private_opportunities ?? 0} />
        <KpiCard label="New (7d)" value={oi?.newly_discovered_7d ?? 0} />
        <KpiCard label="High Relevance (80%+)" value={oi?.high_relevance_matches ?? 0} />
      </div>

      {/* B. Match Analytics & C. Skill Demand */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Match Score Distribution"
            description={`${ma?.total_matches ?? 0} scored · ${ma?.stale_count ?? 0} stale`}
          />
          <div className="space-y-3 p-5">
            {Object.entries(ma?.score_distribution ?? {}).map(([bucket, count]) => (
              <div key={bucket} className="space-y-1 text-xs">
                <div className="flex justify-between text-slate-600">
                  <span className="font-medium uppercase">{bucket.replace("_", "–")}</span>
                  <span className="tabular-nums">{count}</span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-surface-muted">
                  <div
                    className="h-full rounded-full bg-brand transition-all"
                    style={{ width: `${(count / maxBucket) * 100}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Skill Demand Intelligence"
            description={
              si?.insufficient_data
                ? `Insufficient data (sample: ${si.sample_size})`
                : `Sample: ${si?.opportunities_with_parseable_skills ?? 0} opp(s) · Coverage: ${si?.candidate_demand_coverage_pct ?? "—"}%`
            }
          />
          <div className="space-y-2.5 p-5">
            {!si || si.top_skills.length === 0 ? (
              <p className="text-xs text-slate-400">
                No parseable skill demands found in currently stored opportunities.
              </p>
            ) : (
              si.top_skills.slice(0, 8).map((s) => (
                <div key={s.skill} className="space-y-1 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-slate-800">{s.skill}</span>
                    <div className="flex items-center gap-1.5">
                      <Badge tone={s.candidate_has_confirmed ? "green" : "amber"}>
                        {s.candidate_has_confirmed ? "Confirmed" : "Missing"}
                      </Badge>
                      <span className="text-[11px] text-slate-500 tabular-nums">
                        {s.required_count}R / {s.preferred_count}P
                      </span>
                    </div>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-surface-muted">
                    <div
                      className={`h-full rounded-full ${s.candidate_has_confirmed ? "bg-emerald-500" : "bg-amber-500"}`}
                      style={{ width: `${(s.total_mentions / maxSkill) * 100}%` }}
                    />
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      {/* Top Matches Table */}
      <Card>
        <CardHeader
          title="Top Matching Opportunities"
          description="Relevance score is separate from hard eligibility (EligibilityEvaluationService)"
        />
        {(ma?.top_matches?.length ?? 0) === 0 ? (
          <div className="p-5 text-xs text-slate-400">
            No matches calculated yet. Click &quot;Recalculate Matches &amp; Recs&quot; above.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="px-5 py-2.5">Opportunity</th>
                  <th className="px-4 py-2.5">Relevance Score</th>
                  <th className="px-4 py-2.5">Coverage</th>
                  <th className="px-4 py-2.5">Eligibility</th>
                  <th className="px-4 py-2.5">Unknown Factors</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {ma?.top_matches.map((m) => (
                  <tr key={m.opportunity_id}>
                    <td className="px-5 py-3">
                      <div className="font-medium text-slate-900">{m.title}</div>
                      <div className="text-[11px] text-slate-500">
                        {m.organization} · {m.pipeline}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-semibold text-slate-900 tabular-nums">
                      {m.match_score !== null ? `${m.match_score}%` : "UNKNOWN"}
                    </td>
                    <td className="px-4 py-3 text-slate-600 tabular-nums">
                      {m.coverage_pct !== null ? `${m.coverage_pct}%` : "—"}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={ELIG_TONE[m.eligibility_status] || "slate"}>
                        {m.eligibility_status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-[11px] text-slate-500">
                      {m.unknown_factors.length > 0 ? m.unknown_factors.join(", ") : "None"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* D. Application Funnel & E. Deadline Priorities */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Application Funnel"
            description={`${aa?.overview.total_applications ?? 0} total · ${aa?.overview.unique_linked_opportunities ?? 0} linked opp(s)`}
          />
          <div className="space-y-3 p-5">
            {aa?.funnel.stages.map((st) => (
              <div key={st.stage} className="space-y-1 text-xs">
                <div className="flex justify-between text-slate-700">
                  <span className="font-medium">{st.stage}</span>
                  <span className="tabular-nums">
                    {st.count} {st.conversion_from_prev_pct !== null ? `(${st.conversion_from_prev_pct}%)` : ""}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-surface-muted">
                  <div
                    className="h-full rounded-full bg-slate-800"
                    style={{ width: `${(st.count / maxFunnel) * 100}%` }}
                  />
                </div>
              </div>
            ))}
            <p className="pt-1 text-[11px] text-slate-400">{aa?.funnel.note}</p>
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Deadline Priority Intelligence"
            description={`IST reference: ${pi?.reference_date_ist ?? "—"}`}
          />
          <div className="space-y-2 p-5">
            {(pi?.items?.length ?? 0) === 0 ? (
              <p className="text-xs text-slate-400">No upcoming deadlines recorded.</p>
            ) : (
              pi?.items.slice(0, 8).map((d, idx) => (
                <div key={`${d.entity_id}-${d.date_kind}-${idx}`} className="flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="truncate font-medium text-slate-800">{d.title}</div>
                    <div className="text-[11px] text-slate-500">
                      {d.date_kind} · {d.date} ({d.days_remaining}d) · {d.verification_status}
                    </div>
                  </div>
                  <Badge tone={URGENCY_TONE[d.urgency] || "slate"}>{d.urgency}</Badge>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      {/* F. Personalized Recommendations */}
      <Card>
        <CardHeader
          title="Personalized Recommendations"
          description={`${recs.length} active item(s) backed by stored evidence`}
          action={<Sparkles className="h-4 w-4 text-brand" />}
        />
        <div className="space-y-3 p-5">
          {recs.length === 0 ? (
            <p className="text-xs text-slate-400">
              No recommendations yet. Click &quot;Recalculate Matches &amp; Recs&quot; to generate recommendations from actual stored data.
            </p>
          ) : (
            recs.map((r) => (
              <div
                key={r.id}
                className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-border bg-surface-subtle/40 p-4 text-xs"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">{r.title}</span>
                    <Badge tone={PRIORITY_TONE[r.priority] || "slate"}>{r.priority}</Badge>
                    <Badge tone="neutral">{r.rec_type}</Badge>
                    <Badge tone="slate">{r.status}</Badge>
                    {r.feedback_type && <Badge tone="green">FB: {r.feedback_type}</Badge>}
                  </div>
                  <p className="text-slate-700">{r.description}</p>
                  <p className="text-[11px] text-slate-500">Reason: {r.reason}</p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void handleFeedback(r.id, "USEFUL")}
                    className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-white px-2 py-1 text-[11px] text-emerald-700 hover:bg-emerald-50"
                    aria-label={`Useful: ${r.title}`}
                  >
                    <ThumbsUp className="h-3 w-3" />
                    Useful
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleFeedback(r.id, "NOT_INTERESTED")}
                    className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] text-slate-600 hover:bg-slate-50"
                    aria-label={`Not interested: ${r.title}`}
                  >
                    <ThumbsDown className="h-3 w-3" />
                    Not Interested
                  </button>
                  {r.status !== "ACTIONED" && r.status !== "DISMISSED" && (
                    <>
                      <button
                        type="button"
                        onClick={() => void handleRecAction(r.id, "action")}
                        className="inline-flex items-center gap-1 rounded border border-brand/30 bg-white px-2 py-1 text-[11px] text-brand hover:bg-brand-soft"
                      >
                        <Check className="h-3 w-3" />
                        Done
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleRecAction(r.id, "dismiss")}
                        className="inline-flex items-center gap-1 rounded border border-rose-200 bg-white px-2 py-1 text-[11px] text-rose-700 hover:bg-rose-50"
                        aria-label={`Dismiss ${r.title}`}
                      >
                        <X className="h-3 w-3" />
                        Dismiss
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </Card>
    </div>
  );
}

function KpiCard({ label, value }: { label: string; value: number }) {
  return (
    <Card className="p-4">
      <div className="text-[11px] font-medium text-slate-500">{label}</div>
      <div className="mt-1.5 text-xl font-semibold text-slate-900 tabular-nums">{value}</div>
    </Card>
  );
}

