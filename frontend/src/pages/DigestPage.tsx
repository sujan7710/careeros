import { Newspaper, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi, type DigestRecord } from "../services/api";
import { formatToIST } from "../utils/format";

export function DigestPage() {
  const [digest, setDigest] = useState<DigestRecord | null>(null);
  const [history, setHistory] = useState<DigestRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDigest = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [today, hist] = await Promise.all([
        careerosApi.getTodayDigest(),
        careerosApi.getDigestHistory(),
      ]);
      setDigest(today);
      setHistory(hist.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load daily digest.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDigest();
  }, [loadDigest]);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const updated = await careerosApi.generateDigest(true);
      setDigest(updated);
      const hist = await careerosApi.getDigestHistory();
      setHistory(hist.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh digest.");
    } finally {
      setRefreshing(false);
    }
  };

  const s = digest?.summary_json;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface px-5 py-4 shadow-card">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-soft text-brand">
            <Newspaper className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Daily Career Digest {digest ? `· ${digest.digest_date}` : ""}
            </h2>
            <p className="text-xs text-slate-500">
              {digest
                ? `Timezone: ${digest.timezone} · Delivery: ${digest.delivery_status} · Generated ${formatToIST(digest.generated_at)}`
                : "Morning schedule: 08:00 IST (in-app snapshot)"}
            </p>
          </div>
        </div>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void handleRefresh()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          Refresh Snapshot
        </button>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadDigest()} />}

      {loading || !s ? (
        <div className="space-y-3">
          <SkeletonBlock className="h-24 w-full" />
          <SkeletonBlock className="h-24 w-full" />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <DigestSection title="Application Deadlines (Next 7 Days)" count={s.application_deadlines.length}>
            {s.application_deadlines.map((d) => (
              <li key={d.application_id} className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-800">{d.title}</span>
                <Badge tone="amber">{d.date}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Fee Deadlines (Next 7 Days)" count={s.fee_deadlines.length}>
            {s.fee_deadlines.map((d) => (
              <li key={d.application_id} className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-800">{d.title}</span>
                <Badge tone="red">{d.date}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Upcoming Examinations" count={s.upcoming_examinations.length}>
            {s.upcoming_examinations.map((d) => (
              <li key={d.application_id} className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-800">{d.title}</span>
                <Badge tone="blue">{d.date}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Upcoming Interviews" count={s.upcoming_interviews.length}>
            {s.upcoming_interviews.map((d) => (
              <li key={d.application_id} className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-800">{d.title}</span>
                <Badge tone="blue">{d.date}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="New Private Opportunities" count={s.new_opportunities.length}>
            {s.new_opportunities.map((o) => (
              <li key={o.id} className="flex items-center justify-between text-xs">
                <span className="truncate font-medium text-slate-800">{o.title}</span>
                <Badge tone="slate">{o.verification_status}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Government Notices" count={s.government_notices.length}>
            {s.government_notices.map((o) => (
              <li key={o.id} className="flex items-center justify-between text-xs">
                <span className="truncate font-medium text-slate-800">{o.title}</span>
                <Badge tone="amber">{o.verification_status}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Corrigenda & Recruitment Updates" count={s.corrigenda_updates.length}>
            {s.corrigenda_updates.map((c) => (
              <li key={c.relationship_id} className="flex items-center justify-between text-xs">
                <span className="truncate font-medium text-slate-800">{c.title}</span>
                <Badge tone={c.verification_status === "VERIFIED" ? "green" : "amber"}>
                  {c.verification_status}
                </Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Applications Requiring Action" count={s.applications_requiring_action.length}>
            {s.applications_requiring_action.map((a) => (
              <li key={a.application_id} className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-800">{a.title}</span>
                <Badge tone="amber">{a.status}</Badge>
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Eligibility Changes" count={s.eligibility_changes.length}>
            {s.eligibility_changes.map((e) => (
              <li key={e.alert_id} className="text-xs font-medium text-slate-800">
                {e.title}
              </li>
            ))}
          </DigestSection>

          <DigestSection title="Source Monitoring Issues" count={s.source_monitoring_issues.length}>
            {s.source_monitoring_issues.map((m, idx) => (
              <li key={`${m.source_id}-${idx}`} className="text-xs text-rose-700">
                <span className="font-medium">{m.source_name}:</span> {m.error_message || "Failed"}
              </li>
            ))}
          </DigestSection>

          {(s.skill_gap_highlights?.length ?? 0) > 0 && (
            <DigestSection
              title="Persisted Skill Gap Highlights"
              count={s.skill_gap_highlights?.length ?? 0}
            >
              {s.skill_gap_highlights?.map((g) => (
                <li key={g.analysis_id} className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate font-medium text-slate-800">{g.title}</span>
                  <div className="flex shrink-0 gap-1">
                    <Badge tone="green">{g.summary_counts.matched ?? 0} match</Badge>
                    {(g.summary_counts.missing ?? 0) > 0 && (
                      <Badge tone="red">{g.summary_counts.missing} missing</Badge>
                    )}
                  </div>
                </li>
              ))}
            </DigestSection>
          )}
        </div>
      )}

      {history.length > 1 && (
        <Card className="p-4">
          <div className="mb-2 text-xs font-semibold text-slate-800">Digest History</div>
          <div className="flex flex-wrap gap-2">
            {history.map((h) => (
              <button
                key={h.id}
                type="button"
                onClick={() => setDigest(h)}
                className={`rounded-lg border px-3 py-1 text-xs ${
                  digest?.id === h.id
                    ? "border-brand bg-brand-soft text-brand-text"
                    : "border-border bg-surface text-slate-600"
                }`}
              >
                {h.digest_date}
              </button>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function DigestSection({
  title,
  count,
  children,
}: {
  title: string;
  count: number;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader title={title} action={<Badge tone="neutral">{count}</Badge>} />
      <div className="p-4">
        {count === 0 ? (
          <p className="text-xs text-slate-400">No items in this section today.</p>
        ) : (
          <ul className="space-y-2">{children}</ul>
        )}
      </div>
    </Card>
  );
}

