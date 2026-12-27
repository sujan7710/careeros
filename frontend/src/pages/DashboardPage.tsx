import {
  Activity,
  ArrowRight,
  Bell,
  Briefcase,
  CalendarClock,
  ClipboardList,
  Database,
  Landmark,
  Layers,
  RefreshCw,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CategoryBreakdownChart } from "../components/dashboard/CategoryBreakdownChart";
import { StatCard } from "../components/dashboard/StatCard";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import {
  careerosApi,
  type AlertSummary,
  type ApplicationSummary,
} from "../services/api";
import type { DashboardSummary, SourceCheckStatus } from "../types/api";
import { CATEGORY_LABELS, formatToIST } from "../utils/format";

const CHECK_STATUS_TONE: Record<SourceCheckStatus, BadgeTone> = {
  SUCCESS: "green",
  PARTIAL: "amber",
  FAILED: "red",
  RATE_LIMITED: "amber",
  SKIPPED: "slate",
};

export function DashboardPage() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [appSummary, setAppSummary] = useState<ApplicationSummary | null>(null);
  const [alertSummary, setAlertSummary] = useState<AlertSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, apps, alerts] = await Promise.all([
        careerosApi.getDashboardSummary(),
        careerosApi.getApplicationSummary(),
        careerosApi.getAlertSummary(),
      ]);
      setSummary(data);
      setAppSummary(apps);
      setAlertSummary(alerts);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not reach backend dashboard summary endpoint."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const ingestionBanner = (() => {
    const state = summary?.ingestion_state;
    if (!summary || loading) {
      return {
        title: "Loading Ingestion Status",
        desc: "Checking source registry, recent monitoring checks, and persisted opportunities.",
        tone: "slate" as BadgeTone,
        badge: "LOADING",
      };
    }
    if (state === "NO_SOURCES_CONFIGURED") {
      return {
        title: "No Sources Configured Yet",
        desc: "The source registry is empty. Run `python -m app.cli.seed_sources` on the backend to register curated official government portals and any configured private job boards.",
        tone: "amber" as BadgeTone,
        badge: "UNSEEDED",
      };
    }
    if (state === "CONFIGURED_NOT_CHECKED") {
      return {
        title: "Sources Configured — Awaiting First Check",
        desc: `${summary.active_sources} active source(s) registered (${summary.sources_needing_review ?? 0} awaiting review). Trigger a monitoring run from Settings or wait for the 02:00 UTC (07:30 IST) schedule.`,
        tone: "blue" as BadgeTone,
        badge: "PENDING RUN",
      };
    }
    if (state === "COLLECTION_FAILED") {
      return {
        title: "Collection Failed on Active Sources",
        desc: `${summary.sources_failed ?? 0} source(s) failed their latest check. Inspect HTTP status and error details in Settings > Source Registry.`,
        tone: "red" as BadgeTone,
        badge: "FAILED",
      };
    }
    if (state === "ZERO_RESULTS") {
      return {
        title: "Last Check Succeeded — Zero Opportunities Stored",
        desc: `Last successful check: ${formatToIST(summary.last_successful_ingestion_at ?? null)}. Check source parser status and active board configuration in Settings.`,
        tone: "amber" as BadgeTone,
        badge: "0 RESULTS",
      };
    }
    return {
      title: "Live Ingestion Active",
      desc: `${summary.open_opportunities ?? 0} open · ${summary.expired_opportunities ?? 0} expired · ${summary.deadline_unknown_opportunities ?? 0} deadline unknown (${summary.total_opportunities} total) · Last success: ${formatToIST(summary.last_successful_ingestion_at ?? null)}.`,
      tone: "green" as BadgeTone,
      badge: "HEALTHY",
    };
  })();

  return (
    <div className="space-y-6">
      {/* Ingestion Status Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-surface px-5 py-4 shadow-card">
        <div className="flex items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-soft text-brand">
            <Database className="h-4 w-4" strokeWidth={1.9} />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-900">
                {ingestionBanner.title}
              </h2>
              <Badge tone={ingestionBanner.tone}>{ingestionBanner.badge}</Badge>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              {ingestionBanner.desc}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadSummary()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-surface-muted"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <Link
            to="/settings"
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-slate-800"
          >
            Source Registry
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>

      {error && (
        <ErrorBanner
          title="Backend connection error"
          message={error}
          onRetry={() => void loadSummary()}
        />
      )}

      {/* Primary KPI Grid */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-6">
        <StatCard
          label="Total Opportunities"
          value={summary?.total_opportunities ?? 0}
          helper="Verified normalized records"
          icon={Layers}
          loading={loading}
          accent="slate"
        />
        <StatCard
          label="Private-Sector"
          value={summary?.private_opportunities ?? 0}
          helper="Greenhouse · Lever pipelines"
          icon={Briefcase}
          loading={loading}
          accent="slate"
        />
        <StatCard
          label="Government Jobs"
          value={summary?.government_opportunities ?? 0}
          helper={`${summary?.competitive_exams ?? 0} competitive exams`}
          icon={Landmark}
          loading={loading}
          accent="blue"
        />
        <StatCard
          label="Upcoming Deadlines"
          value={summary?.upcoming_deadlines_7d ?? 0}
          helper={`${summary?.upcoming_deadlines_30d ?? 0} due in next 30 days`}
          icon={CalendarClock}
          loading={loading}
          accent="amber"
        />
        <StatCard
          label="Applications Tracked"
          value={appSummary?.total ?? summary?.applications_tracked ?? 0}
          helper={`${appSummary?.upcoming_examinations ?? 0} upcoming exams`}
          icon={ClipboardList}
          loading={loading}
          accent="emerald"
        />
        <StatCard
          label="Unread Alerts"
          value={alertSummary?.unread ?? summary?.unread_alerts ?? 0}
          helper={`${alertSummary?.urgent ?? 0} urgent`}
          icon={Bell}
          loading={loading}
          accent="amber"
        />
      </section>

      {/* Fresher-First Discovery KPI Strip */}
      <section className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <StatCard
          label="Fresher Jobs"
          value={summary?.fresher_jobs ?? 0}
          helper="Description-verified 0–2y"
          icon={Briefcase}
          loading={loading}
          accent="emerald"
        />
        <StatCard
          label="Internships"
          value={summary?.internships ?? 0}
          helper="Paid/unpaid kept distinct"
          icon={Layers}
          loading={loading}
          accent="blue"
        />
        <StatCard
          label="Graduate Trainee"
          value={summary?.graduate_programmes ?? 0}
          helper="GET / MT / campus roles"
          icon={Landmark}
          loading={loading}
          accent="blue"
        />
        <StatCard
          label="Core Engineering"
          value={summary?.core_engineering_opportunities ?? 0}
          helper="Elec/ECE/VLSI/Mech/Auto"
          icon={Layers}
          loading={loading}
          accent="slate"
        />
        <StatCard
          label="Data & AI"
          value={summary?.data_ai_opportunities ?? 0}
          helper="Analytics / ML / AI / Data"
          icon={Activity}
          loading={loading}
          accent="emerald"
        />
        <StatCard
          label="Verified Apply Links"
          value={summary?.verified_application_links ?? 0}
          helper={`${summary?.links_needing_verification ?? 0} pending check · 2026:${summary?.batch_2026_opportunities ?? 0} 2027:${summary?.batch_2027_opportunities ?? 0}`}
          icon={CalendarClock}
          loading={loading}
          accent="amber"
        />
      </section>

      {/* Main Lower Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Source Monitoring Activity */}
        <Card className="lg:col-span-2">
          <CardHeader
            title="Latest Source-Monitoring Activity"
            description="Recent polls across private job boards and official government portals"
            action={
              <Link
                to="/settings"
                className="text-xs font-medium text-brand hover:text-brand-hover"
              >
                View source registry
              </Link>
            }
          />
          {loading ? (
            <div className="space-y-3 p-5">
              <SkeletonBlock className="h-10 w-full" />
              <SkeletonBlock className="h-10 w-full" />
              <SkeletonBlock className="h-10 w-full" />
            </div>
          ) : !summary || summary.latest_source_activity.length === 0 ? (
            <EmptyState
              icon={Activity}
              title="No source checks recorded yet"
              description="Once sources are registered and scheduled collectors run, every HTTP check, discovered count, new listing count, and error status will appear here."
              action={
                <Link
                  to="/settings"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-surface-muted"
                >
                  Open Source Registry
                </Link>
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-5 py-3">Source</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Discovered</th>
                    <th className="px-4 py-3 text-right">New</th>
                    <th className="px-5 py-3 text-right">Checked (IST)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {summary.latest_source_activity.map((item) => (
                    <tr key={item.check_id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-medium text-slate-900">
                        {item.source_name}
                      </td>
                      <td className="px-4 py-3 text-slate-600">
                        {CATEGORY_LABELS[item.category]}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={CHECK_STATUS_TONE[item.status]}>{item.status}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-slate-700">
                        {item.items_discovered}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums font-medium text-slate-900">
                        {item.items_new}
                      </td>
                      <td className="px-5 py-3 text-right text-slate-500">
                        {formatToIST(item.started_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {/* Category Breakdown */}
        <Card>
          <CardHeader
            title="Coverage by Category"
            description="Private &amp; Indian government monitoring scope"
          />
          <div className="p-5">
            {loading ? (
              <div className="space-y-3">
                {Array.from({ length: 6 }).map((_, idx) => (
                  <SkeletonBlock key={idx} className="h-5 w-full" />
                ))}
              </div>
            ) : (
              <CategoryBreakdownChart items={summary?.category_breakdown ?? []} />
            )}
          </div>
          {summary && (
            <div className="border-t border-border bg-surface-subtle/60 px-5 py-3 text-[11px] text-slate-500">
              Active sources: {summary.active_sources} / {summary.total_sources} · Failed:{" "}
              {summary.sources_failed ?? 0} · Unread alerts: {summary.unread_alerts}
            </div>
          )}
        </Card>
      </div>

      {/* Department, Source & Location Breakdown (persisted real counts only) */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader
            title="Opportunities by Department"
            description="Deterministic taxonomy across private &amp; government records"
          />
          <div className="p-5">
            {!summary || (summary.department_breakdown?.length ?? 0) === 0 ? (
              <p className="text-xs text-slate-400">
                No opportunities classified yet. Run ingestion to populate department counts.
              </p>
            ) : (
              <div className="space-y-2">
                {summary.department_breakdown!.map((row) => (
                  <div
                    key={row.department}
                    className="flex items-center justify-between text-xs"
                  >
                    <span className="text-slate-700">{row.department}</span>
                    <span className="font-semibold tabular-nums text-slate-900">
                      {row.count}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Opportunities by Source"
            description="Persisted opportunity count per verified source"
          />
          <div className="p-5">
            {!summary || (summary.source_breakdown?.length ?? 0) === 0 ? (
              <p className="text-xs text-slate-400">
                No source opportunities persisted yet.
              </p>
            ) : (
              <div className="space-y-2">
                {summary.source_breakdown!.map((row) => (
                  <div
                    key={row.source_id}
                    className="flex items-center justify-between text-xs"
                  >
                    <span className="truncate text-slate-700">{row.source_name}</span>
                    <span className="ml-3 font-semibold tabular-nums text-slate-900">
                      {row.count}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Opportunities by Location"
            description="Mutually exclusive categories (sums to total)"
          />
          <div className="p-5">
            {!summary || !summary.location_breakdown ? (
              <p className="text-xs text-slate-400">No location breakdown yet.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {[
                  ["INDIA", "India"],
                  ["INTERNATIONAL_REMOTE", "International Remote"],
                  ["OTHER_INTERNATIONAL", "Other International"],
                  ["UNKNOWN_LOCATION", "Unknown Location"],
                ].map(([key, label]) => (
                  <div key={key} className="flex items-center justify-between">
                    <span className="text-slate-700">{label}</span>
                    <span className="font-semibold tabular-nums text-slate-900">
                      {summary.location_breakdown?.[key] ?? 0}
                    </span>
                  </div>
                ))}
                <div className="mt-2 flex items-center justify-between border-t border-border pt-2 font-semibold text-slate-900">
                  <span>Total Reconciled</span>
                  <span className="tabular-nums">
                    {Object.values(summary.location_breakdown).reduce((a, b) => a + b, 0)}
                  </span>
                </div>
              </div>
            )}
          </div>
        </Card>
      </div>

      {/* Experience Breakdown & Portal Directory (Automated vs Manual-Only) */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader
            title="By Experience Category"
            description="Verified from description text (never title-only)"
          />
          <div className="p-5">
            {!summary?.experience_breakdown ||
            Object.keys(summary.experience_breakdown).length === 0 ? (
              <p className="text-xs text-slate-400">No experience classifications yet.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {Object.entries(summary.experience_breakdown)
                  .sort((a, b) => b[1] - a[1])
                  .map(([key, count]) => (
                    <div key={key} className="flex items-center justify-between">
                      <span className="text-slate-700">{key.replace(/_/g, " ")}</span>
                      <span className="font-semibold tabular-nums text-slate-900">
                        {count}
                      </span>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader
            title="Job & Internship Portals Directory"
            description="Automated free APIs vs manual-link-only portals (zero unauthorized scraping)"
          />
          <div className="overflow-x-auto">
            {!summary?.portal_directory || summary.portal_directory.length === 0 ? (
              <p className="p-5 text-xs text-slate-400">
                Seed the source registry to view automated and manual-link-only portals.
              </p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">Portal</th>
                    <th className="px-3 py-2.5">Access</th>
                    <th className="px-3 py-2.5">Coverage</th>
                    <th className="px-4 py-2.5 text-right">Official Link</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {summary.portal_directory.map((portal) => (
                    <tr key={portal.name} className="hover:bg-surface-subtle/60">
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-slate-900">{portal.name}</div>
                        {portal.portal_focus && (
                          <div className="text-[10px] text-slate-500">{portal.portal_focus}</div>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge
                          tone={
                            portal.review_status === "ACTIVE"
                              ? "green"
                              : portal.authorization_status === "ROBOTS_DISALLOWED"
                                ? "red"
                                : "slate"
                          }
                        >
                          {portal.review_status === "ACTIVE"
                            ? "AUTOMATED"
                            : portal.authorization_status === "ROBOTS_DISALLOWED"
                              ? "MANUAL (ROBOTS)"
                              : "MANUAL LINK"}
                        </Badge>
                      </td>
                      <td className="px-3 py-2.5 text-slate-600">{portal.country_coverage}</td>
                      <td className="px-4 py-2.5 text-right">
                        <a
                          href={portal.base_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="font-medium text-brand hover:text-brand-hover"
                        >
                          Open Portal
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

