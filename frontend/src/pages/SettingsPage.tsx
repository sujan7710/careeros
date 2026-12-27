import { ExternalLink, Play, Radar, RefreshCw, Server } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type { HealthResponse, SourceItem } from "../types/api";
import { CATEGORY_LABELS, formatToIST } from "../utils/format";

interface MonitorRunRow {
  id: string;
  trigger_type: string;
  status: string;
  started_at: string;
  completed_at: string | null;
  sources_targeted: number;
  sources_succeeded: number;
  sources_failed: number;
  items_discovered: number;
  items_new: number;
}

const REVIEW_TONE: Record<string, BadgeTone> = {
  ACTIVE: "green",
  NEEDS_CONNECTOR_REVIEW: "amber",
  PAUSED: "slate",
  DISABLED: "red",
};

export function SettingsPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [runs, setRuns] = useState<MonitorRunRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSettingsData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, s, r] = await Promise.all([
        careerosApi.getHealth(),
        careerosApi.getSources(),
        careerosApi.getMonitorRuns(),
      ]);
      setHealth(h);
      setSources(s.items);
      setRuns(r.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSettingsData();
  }, [loadSettingsData]);

  const handleCheckSource = async (sourceId: string) => {
    setBusyId(sourceId);
    setError(null);
    try {
      await careerosApi.triggerSourceCheck(sourceId);
      await loadSettingsData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Source check failed.");
    } finally {
      setBusyId(null);
    }
  };

  const handleRunBatch = async () => {
    setBusyId("batch");
    setError(null);
    try {
      await careerosApi.runMonitorBatch();
      await loadSettingsData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Monitoring batch failed.");
    } finally {
      setBusyId(null);
    }
  };

  const docsUrl = careerosApi.baseUrl.replace(/\/api\/v1$/, "") + "/docs";

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onRetry={() => void loadSettingsData()} />}

      {/* System Health Card */}
      <Card>
        <CardHeader
          title="System &amp; API Diagnostics"
          description="Live status from backend health endpoint and database connection probe"
          action={
            <a
              href={docsUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-surface-muted"
            >
              OpenAPI Docs
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          }
        />
        {loading ? (
          <div className="p-5">
            <SkeletonBlock className="h-20 w-full" />
          </div>
        ) : health ? (
          <div className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-border bg-surface-subtle p-3.5">
              <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500">
                <Server className="h-3.5 w-3.5" />
                API Status
              </div>
              <div className="mt-2">
                <Badge tone={health.status === "ok" ? "green" : "red"}>
                  {health.status.toUpperCase()}
                </Badge>
              </div>
              <div className="mt-1.5 text-[11px] text-slate-500">
                v{health.version} · {health.environment}
              </div>
            </div>
            <div className="rounded-lg border border-border bg-surface-subtle p-3.5">
              <div className="text-[11px] font-medium text-slate-500">Database</div>
              <div className="mt-2">
                <Badge tone={health.database.status === "connected" ? "green" : "red"}>
                  {health.database.status.toUpperCase()}
                </Badge>
              </div>
              <div className="mt-1.5 text-[11px] text-slate-500">
                Dialect: {health.database.dialect}
              </div>
            </div>
            <div className="rounded-lg border border-border bg-surface-subtle p-3.5">
              <div className="text-[11px] font-medium text-slate-500">API Base URL</div>
              <div className="mt-2 truncate font-mono text-[11px] text-slate-800">
                {careerosApi.baseUrl}
              </div>
              <div className="mt-1.5 text-[11px] text-slate-500">Versioned REST (/api/v1)</div>
            </div>
            <div className="rounded-lg border border-border bg-surface-subtle p-3.5">
              <div className="text-[11px] font-medium text-slate-500">Server Time (IST)</div>
              <div className="mt-2 text-xs font-medium text-slate-900">
                {formatToIST(health.timestamp_utc)}
              </div>
              <div className="mt-1.5 text-[11px] text-slate-500">Stored internally in UTC</div>
            </div>
          </div>
        ) : null}
      </Card>

      {/* Source Registry & Monitoring Table */}
      <Card>
        <CardHeader
          title="Source Registry &amp; Monitoring"
          description="Distinguishes registered sources needing review from active, verified sources"
          action={
            <button
              type="button"
              disabled={busyId !== null}
              onClick={() => void handleRunBatch()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" />
              {busyId === "batch" ? "Running..." : "Run Enabled Sources"}
            </button>
          }
        />
        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-10 w-full" />
            <SkeletonBlock className="h-10 w-full" />
          </div>
        ) : sources.length === 0 ? (
          <EmptyState
            icon={Radar}
            title="No sources registered in database yet"
            description="Run `python -m app.cli.seed_sources` inside the backend container (or scripts/seed_sources.py locally) to register official government portals and any configured private Greenhouse/Lever boards."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">Source Name</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Review Status</th>
                  <th className="px-4 py-3">Active</th>
                  <th className="px-4 py-3">Last Status</th>
                  <th className="px-4 py-3">Last Success (IST)</th>
                  <th className="px-5 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {sources.map((src) => (
                  <tr key={src.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium text-slate-900">
                      <a
                        href={src.base_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="hover:text-brand"
                      >
                        {src.name}
                      </a>
                    </td>
                    <td className="px-4 py-3">{CATEGORY_LABELS[src.category]}</td>
                    <td className="px-4 py-3">
                      <Badge tone={REVIEW_TONE[src.review_status || "NEEDS_CONNECTOR_REVIEW"] || "slate"}>
                        {src.review_status || "NEEDS_CONNECTOR_REVIEW"}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={src.is_active ? "green" : "slate"}>
                        {src.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{src.last_status || "Never"}</td>
                    <td className="px-4 py-3 text-slate-500">
                      {formatToIST(src.last_successful_check_at || null)}
                    </td>
                    <td className="px-5 py-3 text-right">
                      {src.review_status === "ACTIVE" ? (
                        <button
                          type="button"
                          disabled={busyId !== null}
                          onClick={() => void handleCheckSource(src.id)}
                          className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                          <RefreshCw
                            className={`h-3 w-3 ${busyId === src.id ? "animate-spin" : ""}`}
                          />
                          Check Now
                        </button>
                      ) : (
                        <span className="text-[11px] text-amber-700">Review required</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Monitoring Run History */}
      <Card>
        <CardHeader
          title="Monitoring Run History"
          description="Recent batch monitoring executions triggered manually or by Celery Beat"
        />
        {runs.length === 0 ? (
          <div className="px-5 py-8 text-center text-xs text-slate-400">
            No monitoring runs recorded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase text-slate-500">
                <tr>
                  <th className="px-5 py-3">Started (IST)</th>
                  <th className="px-4 py-3">Trigger</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Targeted</th>
                  <th className="px-4 py-3 text-right">Succeeded</th>
                  <th className="px-4 py-3 text-right">Failed</th>
                  <th className="px-5 py-3 text-right">Discovered / New</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {runs.map((run) => (
                  <tr key={run.id}>
                    <td className="px-5 py-2.5 text-slate-700">{formatToIST(run.started_at)}</td>
                    <td className="px-4 py-2.5 text-slate-600">{run.trigger_type}</td>
                    <td className="px-4 py-2.5">
                      <Badge
                        tone={
                          run.status === "COMPLETED"
                            ? "green"
                            : run.status === "PARTIAL"
                              ? "amber"
                              : "red"
                        }
                      >
                        {run.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{run.sources_targeted}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{run.sources_succeeded}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{run.sources_failed}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums">
                      {run.items_discovered} / {run.items_new}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
