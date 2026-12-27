import { Briefcase, ExternalLink, FileSearch, Search, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type {
  GeographicScope,
  OpportunityCategory,
  OpportunityStatus,
  OpportunitySummary,
  PayStatus,
  PipelineType,
  ResumeSummary,
  SkillGapAnalysis,
  SkillGapStatus,
} from "../types/api";
import {
  CATEGORY_LABELS,
  formatEnumLabel,
  formatINRAnnual,
  formatToIST,
} from "../utils/format";

const PRIMARY_DEPARTMENTS = [
  "Computer Science / IT",
  "Data Science / Data Analytics / AI / ML",
  "Electrical Engineering",
  "Electronics / ECE",
  "Semiconductor / VLSI",
  "Mechanical Engineering",
  "Automotive Engineering",
  "Manufacturing / Production",
  "Civil Engineering",
  "Chemical Engineering",
  "Biotechnology / Biomedical",
  "Aerospace Engineering",
  "Finance / Accounting",
  "HR",
  "Management / Operations",
  "Sales / Marketing",
  "Design / Product",
  "Legal / Compliance",
  "Healthcare / Life Sciences",
  "Research / Education",
  "Other",
] as const;

type SectorTab =
  | "ALL"
  | "FRESHER"
  | "CLOSING_SOON"
  | "INTERNSHIPS"
  | "GRAD_PROG"
  | "CORE_ENG"
  | "DATA_AI"
  | "REMOTE"
  | "PRIVATE"
  | "UPSC"
  | "BANKING"
  | "TNPSC"
  | "OTHER_GOVT";

export function OpportunitiesPage() {
  const [items, setItems] = useState<OpportunitySummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [sectorTab, setSectorTab] = useState<SectorTab>("ALL");
  const [search, setSearch] = useState("");
  const [pipeline, setPipeline] = useState<PipelineType | "">("");
  const [category, setCategory] = useState<OpportunityCategory | "">("");
  const [departmentFilter, setDepartmentFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<OpportunityStatus | "">("");
  const [payStatus, setPayStatus] = useState<PayStatus | "">("");
  const [geoScope, setGeoScope] = useState<GeographicScope | "">("");
  const [expCategory, setExpCategory] = useState<string>("");
  const [gradYear, setGradYear] = useState<string>("");
  const [workMode, setWorkMode] = useState<"" | "REMOTE" | "HYBRID" | "ONSITE">("");
  const [specialization, setSpecialization] = useState<string>("");
  const [sortMode, setSortMode] = useState<"fresher_priority" | "deadline" | "recent">("fresher_priority");
  const [fresherOnly, setFresherOnly] = useState(false);
  const [internshipOnly, setInternshipOnly] = useState(false);
  const [gradProgOnly, setGradProgOnly] = useState(false);
  const [coreEngOnly, setCoreEngOnly] = useState(false);
  const [dataAiOnly, setDataAiOnly] = useState(false);
  const [closingDays, setClosingDays] = useState<number | undefined>(undefined);

  // Skill gap panel state (kept strictly separate from EligibilityEvaluationService)
  const [gapTarget, setGapTarget] = useState<OpportunitySummary | null>(null);
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState<string>("");
  const [gapAnalysis, setGapAnalysis] = useState<SkillGapAnalysis | null>(null);
  const [gapLoading, setGapLoading] = useState(false);

  const GAP_TONE: Record<SkillGapStatus, BadgeTone> = {
    MATCHED: "green",
    PARTIAL_MATCH: "amber",
    MISSING: "red",
    UNKNOWN: "slate",
    NEEDS_REVIEW: "amber",
  };

  const openSkillGap = async (opp: OpportunitySummary) => {
    setGapTarget(opp);
    setGapAnalysis(null);
    setGapLoading(true);
    try {
      const [resList, existing] = await Promise.all([
        careerosApi.getResumes(),
        careerosApi.getOpportunitySkillGaps(opp.id),
      ]);
      setResumes(resList.items);
      const active = resList.items.find((r) => r.is_active) ?? resList.items[0];
      setSelectedResumeId(active?.id ?? "");
      if (existing.items.length > 0) {
        setGapAnalysis(existing.items[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load skill gap data.");
    } finally {
      setGapLoading(false);
    }
  };

  const runSkillGap = async () => {
    if (!gapTarget || !selectedResumeId) return;
    setGapLoading(true);
    setError(null);
    try {
      const result = await careerosApi.analyzeSkillGap({
        resume_id: selectedResumeId,
        opportunity_id: gapTarget.id,
      });
      setGapAnalysis(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Skill gap analysis failed.");
    } finally {
      setGapLoading(false);
    }
  };

  const applySectorTab = (tab: SectorTab) => {
    setSectorTab(tab);
    setPipeline("");
    setCategory("");
    setFresherOnly(false);
    setInternshipOnly(false);
    setGradProgOnly(false);
    setCoreEngOnly(false);
    setDataAiOnly(false);
    setClosingDays(undefined);
    setWorkMode("");

    if (tab === "FRESHER") {
      setFresherOnly(true);
      setSortMode("fresher_priority");
    } else if (tab === "CLOSING_SOON") {
      setFresherOnly(true);
      setClosingDays(14);
      setSortMode("deadline");
    } else if (tab === "INTERNSHIPS") {
      setInternshipOnly(true);
      setSortMode("fresher_priority");
    } else if (tab === "GRAD_PROG") {
      setGradProgOnly(true);
      setSortMode("fresher_priority");
    } else if (tab === "CORE_ENG") {
      setCoreEngOnly(true);
    } else if (tab === "DATA_AI") {
      setDataAiOnly(true);
    } else if (tab === "REMOTE") {
      setWorkMode("REMOTE");
    } else if (tab === "PRIVATE") {
      setPipeline("PRIVATE");
      setCategory("PRIVATE");
    } else if (tab === "UPSC") {
      setPipeline("GOVERNMENT");
      setCategory("UPSC");
    } else if (tab === "BANKING") {
      setPipeline("GOVERNMENT");
      setCategory("BANKING");
    } else if (tab === "TNPSC") {
      setPipeline("GOVERNMENT");
      setCategory("TNPSC");
    } else if (tab === "OTHER_GOVT") {
      setPipeline("GOVERNMENT");
    }
  };

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await careerosApi.getOpportunities({
        search: search || undefined,
        pipeline: pipeline || undefined,
        category: category || undefined,
        department: departmentFilter || undefined,
        status: statusFilter || undefined,
        pay_status: payStatus || undefined,
        geographic_scope: geoScope || undefined,
        work_mode: workMode || undefined,
        experience_category: expCategory || undefined,
        graduation_year: gradYear ? Number(gradYear) : undefined,
        specialization: specialization || undefined,
        fresher_only: fresherOnly || undefined,
        internship_only: internshipOnly || undefined,
        graduate_programme_only: gradProgOnly || undefined,
        core_engineering_only: coreEngOnly || undefined,
        data_ai_only: dataAiOnly || undefined,
        closing_within_days: closingDays,
        sort: sortMode,
        limit: 25,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load opportunities.");
    } finally {
      setLoading(false);
    }
  }, [
    search,
    pipeline,
    category,
    departmentFilter,
    statusFilter,
    payStatus,
    geoScope,
    workMode,
    expCategory,
    gradYear,
    specialization,
    fresherOnly,
    internshipOnly,
    gradProgOnly,
    coreEngOnly,
    dataAiOnly,
    closingDays,
    sortMode,
  ]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void fetchData();
    }, 200);
    return () => clearTimeout(timer);
  }, [fetchData]);

  return (
    <div className="space-y-5">
      {/* Fresher-First & Sector Quick Views */}
      <div className="flex flex-wrap gap-2">
        {(
          [
            ["ALL", "All Opportunities"],
            ["FRESHER", "Latest Fresher Jobs"],
            ["CLOSING_SOON", "Closing Soon"],
            ["INTERNSHIPS", "Internships"],
            ["GRAD_PROG", "Graduate Trainee"],
            ["CORE_ENG", "Core Engineering"],
            ["DATA_AI", "Data & AI"],
            ["REMOTE", "Remote"],
            ["PRIVATE", "Private Sector"],
            ["UPSC", "UPSC"],
            ["BANKING", "Banking"],
            ["TNPSC", "TNPSC"],
            ["OTHER_GOVT", "All Government"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => applySectorTab(key)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              sectorTab === key
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-border bg-surface text-slate-600 hover:bg-surface-muted"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Filters Bar */}
      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <div className="relative md:col-span-3">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search title, organization, location..."
              className="w-full rounded-lg border border-border bg-surface py-2 pl-9 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/15"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as OpportunityStatus | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-1"
            aria-label="Filter by application status"
          >
            <option value="">All Status</option>
            <option value="ACTIVE">Open</option>
            <option value="EXPIRED">Expired</option>
            <option value="UNKNOWN">Deadline Unknown</option>
            <option value="CANCELLED">Cancelled</option>
          </select>

          <select
            value={pipeline}
            onChange={(e) => setPipeline(e.target.value as PipelineType | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
          >
            <option value="">All Pipelines</option>
            <option value="PRIVATE">Private Sector</option>
            <option value="GOVERNMENT">Government</option>
          </select>

          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as OpportunityCategory | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
          >
            <option value="">All Categories</option>
            {Object.entries(CATEGORY_LABELS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>

          <select
            value={geoScope}
            onChange={(e) => setGeoScope(e.target.value as GeographicScope | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
          >
            <option value="">All Locations</option>
            <option value="ALL_INDIA">All India</option>
            <option value="TAMIL_NADU">Tamil Nadu</option>
            <option value="STATE_SPECIFIC">State Specific</option>
          </select>

          <select
            value={departmentFilter}
            onChange={(e) => setDepartmentFilter(e.target.value)}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
            aria-label="Filter by department"
          >
            <option value="">All Departments</option>
            {PRIMARY_DEPARTMENTS.map((dept) => (
              <option key={dept} value={dept}>
                {dept}
              </option>
            ))}
          </select>

          <select
            value={payStatus}
            onChange={(e) => setPayStatus(e.target.value as PayStatus | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
          >
            <option value="">All Pay Statuses</option>
            <option value="DISCLOSED">Disclosed</option>
            <option value="PAY_NOT_DISCLOSED">Pay Not Disclosed</option>
            <option value="UNKNOWN">Unknown</option>
          </select>

          <select
            value={expCategory}
            onChange={(e) => setExpCategory(e.target.value)}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-3"
            aria-label="Filter by experience category"
          >
            <option value="">All Experience Levels</option>
            <option value="INTERNSHIP">Internship</option>
            <option value="FRESHER_0Y">Fresher / 0 yrs</option>
            <option value="ENTRY_0_1Y">Entry Level / 0–1 yrs</option>
            <option value="EARLY_0_2Y">Early Career / 0–2 yrs</option>
            <option value="JUNIOR_1_3Y">Junior / 1–3 yrs</option>
            <option value="EXPERIENCED_3PLUS">Experienced / 3+ yrs</option>
            <option value="UNKNOWN">Unknown</option>
          </select>

          <select
            value={gradYear}
            onChange={(e) => setGradYear(e.target.value)}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
            aria-label="Filter by graduation year"
          >
            <option value="">Any Batch</option>
            <option value="2026">2026 Batch</option>
            <option value="2027">2027 Batch</option>
            <option value="2025">2025 Batch</option>
            <option value="2028">2028 Batch</option>
          </select>

          <select
            value={workMode}
            onChange={(e) => setWorkMode(e.target.value as "" | "REMOTE" | "HYBRID" | "ONSITE")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
            aria-label="Filter by remote status"
          >
            <option value="">Any Work Mode</option>
            <option value="REMOTE">Remote</option>
            <option value="HYBRID">Hybrid</option>
            <option value="ONSITE">On-site</option>
          </select>

          <input
            type="text"
            value={specialization}
            onChange={(e) => setSpecialization(e.target.value)}
            placeholder="Specialization or skill (e.g. Python, VLSI)"
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-brand focus:outline-none md:col-span-3"
          />

          <select
            value={sortMode}
            onChange={(e) => setSortMode(e.target.value as "fresher_priority" | "deadline" | "recent")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-700 focus:border-brand focus:outline-none md:col-span-2"
            aria-label="Sort opportunities"
          >
            <option value="fresher_priority">Sort: Fresher Priority</option>
            <option value="deadline">Sort: Closing Soon</option>
            <option value="recent">Sort: Most Recent</option>
          </select>
        </div>
      </Card>

      {error && <ErrorBanner message={error} onRetry={() => void fetchData()} />}

      <Card>
        <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
          <h2 className="text-sm font-semibold text-slate-900">
            Normalized Opportunities
          </h2>
          <span className="text-xs font-medium text-slate-500 tabular-nums">
            {total} result{total === 1 ? "" : "s"}
          </span>
        </div>

        {loading ? (
          <div className="space-y-3 p-5">
            {Array.from({ length: 4 }).map((_, i) => (
              <SkeletonBlock key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={Briefcase}
            title="No opportunities collected yet"
            description="CAREEROS never displays fabricated job listings. Once Greenhouse, Lever, and official government collectors run, verified opportunities will appear here with original source URLs and explicit PAY_NOT_DISCLOSED statuses where salaries are omitted."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">Role &amp; Organization</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Location</th>
                  <th className="px-4 py-3">Compensation</th>
                  <th className="px-4 py-3">Deadline (IST)</th>
                  <th className="px-5 py-3 text-right">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((opp) => (
                  <tr key={opp.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3.5">
                      <div className="font-medium text-slate-900">{opp.title}</div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {opp.organization} · {formatEnumLabel(opp.opportunity_type)}
                        {typeof opp.metadata_json?.specialization === "string" &&
                          ` · ${opp.metadata_json.specialization}`}
                        {typeof opp.metadata_json?.banking_role_category === "string" &&
                          opp.metadata_json.banking_role_category !== "OTHER" &&
                          ` · ${opp.metadata_json.banking_role_category}`}
                        {typeof opp.metadata_json?.upsc_notice_kind === "string" &&
                          ` · ${formatEnumLabel(opp.metadata_json.upsc_notice_kind)}`}
                        {typeof opp.metadata_json?.experience_level === "string" &&
                          opp.metadata_json.experience_level !== "UNKNOWN" &&
                          ` · ${formatEnumLabel(opp.metadata_json.experience_level)}`}
                      </div>
                      <div className="mt-0.5 text-[10px] text-slate-400">
                        Source:{" "}
                        {typeof opp.metadata_json?.attribution === "string"
                          ? opp.metadata_json.attribution
                          : opp.source_name || "Official Source"}
                        {opp.metadata_json?.is_direct_employer === true ? " (Direct Employer)" : ""}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {opp.metadata_json?.is_fresher_friendly === true && (
                          <Badge tone="green">Fresher Friendly</Badge>
                        )}
                        {opp.metadata_json?.is_internship === true && (
                          <Badge tone="blue">
                            Internship
                            {typeof opp.metadata_json?.internship_pay_status === "string" &&
                            opp.metadata_json.internship_pay_status !== "UNKNOWN"
                              ? ` · ${opp.metadata_json.internship_pay_status}`
                              : " · Pay Unknown"}
                          </Badge>
                        )}
                        {opp.metadata_json?.is_graduate_programme === true && (
                          <Badge tone="blue">Graduate Programme</Badge>
                        )}
                        {Array.isArray(opp.metadata_json?.graduation_years) &&
                          (opp.metadata_json.graduation_years as number[]).length > 0 && (
                            <Badge tone="slate">
                              Batch {(opp.metadata_json.graduation_years as number[]).join("/")}
                            </Badge>
                          )}
                      </div>
                      {Array.isArray(opp.metadata_json?.required_skills) &&
                        opp.metadata_json.required_skills.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {(opp.metadata_json.required_skills as string[]).slice(0, 4).map((skill) => (
                              <span
                                key={skill}
                                className="rounded bg-surface-muted px-1.5 py-0.5 text-[10px] text-slate-600"
                              >
                                {skill}
                              </span>
                            ))}
                          </div>
                        )}
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="space-y-1">
                        <Badge tone={opp.pipeline === "GOVERNMENT" ? "blue" : "neutral"}>
                          {CATEGORY_LABELS[opp.category]}
                        </Badge>
                        {opp.department && (
                          <div className="text-[10px] text-slate-500">{opp.department}</div>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3.5 text-slate-600">
                      <div>
                        {opp.location_text || opp.state || formatEnumLabel(opp.geographic_scope)}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {opp.metadata_json?.location_category === "INDIA" && (
                          <Badge tone="green">India</Badge>
                        )}
                        {(opp.metadata_json?.location_category === "INTERNATIONAL_REMOTE" ||
                          opp.metadata_json?.is_international_remote === true) && (
                          <Badge tone="blue">Intl Remote</Badge>
                        )}
                        {opp.metadata_json?.location_category === "OTHER_INTERNATIONAL" && (
                          <Badge tone="slate">Other Intl</Badge>
                        )}
                        {opp.metadata_json?.location_category === "UNKNOWN_LOCATION" && (
                          <Badge tone="amber">Unknown Loc</Badge>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3.5">
                      {opp.pay_level ? (
                        <span className="font-medium text-slate-800">{opp.pay_level}</span>
                      ) : opp.pay_status === "PAY_NOT_DISCLOSED" ? (
                        <Badge tone="slate">PAY_NOT_DISCLOSED</Badge>
                      ) : (
                        <span className="text-slate-700">
                          {formatINRAnnual(
                            opp.compensation_min_annual,
                            opp.compensation_max_annual,
                            opp.pay_status
                          )}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 text-slate-600">
                      <div className="space-y-1">
                        {opp.status === "EXPIRED" ? (
                          <Badge tone="red">EXPIRED</Badge>
                        ) : opp.status === "CANCELLED" ? (
                          <Badge tone="red">CANCELLED</Badge>
                        ) : opp.status === "UNKNOWN" || !opp.application_deadline_at ? (
                          <Badge tone="amber">DEADLINE UNKNOWN</Badge>
                        ) : (
                          <Badge tone="green">OPEN</Badge>
                        )}
                        {opp.application_deadline_at && (
                          <div className="text-[11px] text-slate-500">
                            {formatToIST(opp.application_deadline_at, false)}
                          </div>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <div className="inline-flex items-center gap-3">
                        <button
                          type="button"
                          onClick={() => void openSkillGap(opp)}
                          className="inline-flex items-center gap-1 font-medium text-slate-700 hover:text-brand"
                        >
                          <FileSearch className="h-3.5 w-3.5" />
                          Skill Gap
                        </button>
                        {(() => {
                          const appUrl =
                            typeof opp.metadata_json?.application_url === "string"
                              ? opp.metadata_json.application_url
                              : opp.source_url;
                          const linkStatus =
                            typeof opp.metadata_json?.application_link_status === "string"
                              ? opp.metadata_json.application_link_status
                              : "AVAILABLE";
                          const btnLabel =
                            typeof opp.metadata_json?.application_button_label === "string"
                              ? opp.metadata_json.application_button_label
                              : opp.status === "EXPIRED" || opp.status === "CANCELLED"
                                ? "Application Closed"
                                : opp.pipeline === "GOVERNMENT"
                                  ? "Apply Through Official Notification"
                                  : "Apply on Company Website";
                          if (
                            linkStatus === "CLOSED" ||
                            linkStatus === "APPLICATION_CLOSED" ||
                            linkStatus === "UNAVAILABLE" ||
                            linkStatus === "HOMEPAGE_REJECTED" ||
                            !appUrl
                          ) {
                            return (
                              <span className="inline-flex items-center gap-1 rounded border border-border bg-surface-muted px-2 py-1 text-[11px] font-medium text-slate-500">
                                {linkStatus === "APPLICATION_CLOSED" ? "Application Closed" : btnLabel}
                              </span>
                            );
                          }
                          const verifiedTone =
                            linkStatus === "APPLICATION_OPEN" || linkStatus === "DESTINATION_VERIFIED"
                              ? "green"
                              : linkStatus === "HTTP_REACHABLE"
                                ? "blue"
                                : "amber";
                          const verifiedTag =
                            linkStatus === "APPLICATION_OPEN"
                              ? "Open (Verified)"
                              : linkStatus === "DESTINATION_VERIFIED"
                                ? "Dest. Verified"
                                : linkStatus === "HTTP_REACHABLE"
                                  ? "HTTP Reachable"
                                  : linkStatus === "VERIFICATION_UNAVAILABLE"
                                    ? "Unverified"
                                    : "Syntax Only";
                          return (
                            <div className="flex flex-col items-end gap-1">
                              <a
                                href={appUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 rounded bg-brand px-2.5 py-1 text-[11px] font-medium text-white hover:bg-brand-hover"
                              >
                                {btnLabel}
                                <ExternalLink className="h-3 w-3" />
                              </a>
                              <Badge tone={verifiedTone}>{verifiedTag}</Badge>
                            </div>
                          );
                        })()}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {gapTarget && (
        <Card>
          <CardHeader
            title={`Skill Gap Analysis · ${gapTarget.title}`}
            description="Informational comparison only — formal eligibility is evaluated separately by the Eligibility Engine."
            action={
              <button
                type="button"
                onClick={() => setGapTarget(null)}
                className="rounded p-1 text-slate-500 hover:bg-slate-100"
                aria-label="Close skill gap panel"
              >
                <X className="h-4 w-4" />
              </button>
            }
          />
          <div className="space-y-4 p-5">
            {resumes.length === 0 ? (
              <p className="text-xs text-slate-600">
                No resume uploaded yet. Upload a PDF resume on the Resumes page to run a skill gap check.
              </p>
            ) : (
              <div className="flex flex-wrap items-end gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-700">Resume Version</label>
                  <select
                    value={selectedResumeId}
                    onChange={(e) => setSelectedResumeId(e.target.value)}
                    className="mt-1 block rounded-lg border border-border bg-surface px-3 py-1.5 text-xs"
                  >
                    {resumes.map((r) => (
                      <option key={r.id} value={r.id}>
                        v{r.version_number} · {r.title} {r.is_active ? "(Active)" : ""}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="button"
                  disabled={gapLoading || !selectedResumeId}
                  onClick={() => void runSkillGap()}
                  className="rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {gapLoading ? "Analyzing..." : "Analyze Skills"}
                </button>
              </div>
            )}

            {gapAnalysis && (
              <div className="space-y-3">
                <div className="rounded-lg border border-border bg-surface-subtle p-3 text-xs text-slate-700">
                  {gapAnalysis.overall_note}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border bg-surface-subtle text-[11px] uppercase text-slate-500">
                      <tr>
                        <th className="px-4 py-2">Requirement</th>
                        <th className="px-4 py-2">Level</th>
                        <th className="px-4 py-2">Status</th>
                        <th className="px-4 py-2">Explanation &amp; Evidence</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {gapAnalysis.items.map((it) => (
                        <tr key={it.id}>
                          <td className="px-4 py-2.5 font-medium text-slate-900">
                            {it.normalized_skill || it.requirement_text}
                          </td>
                          <td className="px-4 py-2.5">
                            <Badge tone={it.requirement_level === "MANDATORY" ? "blue" : "slate"}>
                              {it.requirement_level}
                            </Badge>
                          </td>
                          <td className="px-4 py-2.5">
                            <Badge tone={GAP_TONE[it.status]}>{it.status}</Badge>
                          </td>
                          <td className="px-4 py-2.5 text-slate-600">
                            <div>{it.explanation}</div>
                            {it.resume_evidence && (
                              <div className="mt-0.5 text-[11px] text-slate-500">
                                Resume{it.resume_page_number ? ` (p.${it.resume_page_number})` : ""}:{" "}
                                &quot;{it.resume_evidence}&quot;
                              </div>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

