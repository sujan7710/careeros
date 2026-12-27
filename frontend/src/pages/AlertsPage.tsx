import { Bell, Check, RefreshCw, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi, type AlertItem, type AlertSummary } from "../services/api";
import { formatEnumLabel, formatToIST } from "../utils/format";

const SEVERITY_TONE: Record<string, BadgeTone> = {
  URGENT: "red",
  WARNING: "amber",
  INFO: "blue",
};

export function AlertsPage() {
  const [items, setItems] = useState<AlertItem[]>([]);
  const [summary, setSummary] = useState<AlertSummary | null>(null);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [listRes, sumRes] = await Promise.all([
        careerosApi.getAlerts({ alert_type: categoryFilter || undefined, limit: 100 }),
        careerosApi.getAlertSummary(),
      ]);
      setItems(listRes.items);
      setSummary(sumRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load alerts.");
    } finally {
      setLoading(false);
    }
  }, [categoryFilter]);

  useEffect(() => {
    void loadAlerts();
  }, [loadAlerts]);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      await careerosApi.generateAlerts();
      await loadAlerts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate alerts.");
    } finally {
      setGenerating(false);
    }
  };

  const handleRead = async (id: string) => {
    await careerosApi.markAlertRead(id);
    await loadAlerts();
  };

  const handleDismiss = async (id: string) => {
    await careerosApi.dismissAlert(id);
    await loadAlerts();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <Badge tone="blue">Total: {summary?.total ?? 0}</Badge>
          <Badge tone="amber">Unread: {summary?.unread ?? 0}</Badge>
          <Badge tone="red">Urgent: {summary?.urgent ?? 0}</Badge>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs"
          >
            <option value="">All Categories</option>
            <option value="APPLICATION_DEADLINE">Application Deadline</option>
            <option value="FEE_PAYMENT_DEADLINE">Fee Payment Deadline</option>
            <option value="EXAMINATION_REMINDER">Examination Reminder</option>
            <option value="INTERVIEW_REMINDER">Interview Reminder</option>
            <option value="CORRIGENDUM">Corrigendum</option>
            <option value="RECRUITMENT_CANCELLED">Recruitment Cancelled</option>
            <option value="VACANCY_CHANGED">Vacancy Changed</option>
            <option value="ELIGIBILITY_CHANGED">Eligibility Changed</option>
            <option value="SOURCE_MONITORING_FAILURE">Source Failure</option>
          </select>
          <button
            type="button"
            disabled={generating}
            onClick={() => void handleGenerate()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${generating ? "animate-spin" : ""}`} />
            Check Alerts Now
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadAlerts()} />}

      <Card>
        <CardHeader
          title="Intelligent Alerts"
          description="Deduplicated alerts across deadlines (7/3/1/0d), exams, corrigenda, and eligibility changes"
        />
        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-12 w-full" />
            <SkeletonBlock className="h-12 w-full" />
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={Bell}
            title="No alerts right now"
            description="Alerts are generated automatically by scheduled jobs or when you click 'Check Alerts Now'. Duplicate alerts for the same event are prevented."
          />
        ) : (
          <div className="divide-y divide-border">
            {items.map((alert) => (
              <div
                key={alert.id}
                className={`flex flex-wrap items-start justify-between gap-3 px-5 py-4 ${
                  alert.status === "DISMISSED" ? "opacity-55" : ""
                }`}
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={SEVERITY_TONE[alert.severity] || "slate"}>
                      {alert.severity}
                    </Badge>
                    <Badge tone="neutral">{formatEnumLabel(alert.alert_type)}</Badge>
                    <Badge tone={alert.status === "READ" ? "green" : "slate"}>
                      {alert.status}
                    </Badge>
                  </div>
                  <div className="text-sm font-medium text-slate-900">{alert.title}</div>
                  <p className="text-xs text-slate-600">{alert.message}</p>
                  <div className="text-[11px] text-slate-400">
                    {alert.event_date ? `Event date: ${alert.event_date} · ` : ""}
                    Created: {formatToIST(alert.created_at)}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {alert.status !== "READ" && alert.status !== "DISMISSED" && (
                    <button
                      type="button"
                      onClick={() => void handleRead(alert.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100"
                    >
                      <Check className="h-3 w-3" />
                      Mark Read
                    </button>
                  )}
                  {alert.status !== "DISMISSED" && (
                    <button
                      type="button"
                      onClick={() => void handleDismiss(alert.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
                    >
                      <X className="h-3 w-3" />
                      Dismiss
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

