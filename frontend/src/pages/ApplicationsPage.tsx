import {
  ClipboardList,
  ExternalLink,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import {
  careerosApi,
  type ApplicationItem,
  type ApplicationStatus,
  type ApplicationSummary,
  type ApplicationType,
} from "../services/api";
import type { ResumeSummary } from "../types/api";
import { formatEnumLabel } from "../utils/format";

const STATUS_OPTIONS: ApplicationStatus[] = [
  "INTERESTED",
  "ELIGIBILITY_REVIEW",
  "READY_TO_APPLY",
  "APPLIED",
  "FEE_PENDING",
  "SUBMITTED",
  "EXAM_SCHEDULED",
  "INTERVIEW_SCHEDULED",
  "SELECTED",
  "REJECTED",
  "WITHDRAWN",
  "EXPIRED",
];

const STATUS_TONE: Record<string, BadgeTone> = {
  INTERESTED: "slate",
  ELIGIBILITY_REVIEW: "amber",
  READY_TO_APPLY: "blue",
  APPLIED: "blue",
  FEE_PENDING: "amber",
  SUBMITTED: "green",
  EXAM_SCHEDULED: "blue",
  INTERVIEW_SCHEDULED: "blue",
  SELECTED: "green",
  REJECTED: "red",
  WITHDRAWN: "slate",
  EXPIRED: "red",
};

const INPUT_CLS =
  "mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-900 focus:border-brand focus:outline-none";

export function ApplicationsPage() {
  const [items, setItems] = useState<ApplicationItem[]>([]);
  const [summary, setSummary] = useState<ApplicationSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<ApplicationStatus | "">("");
  const [typeFilter, setTypeFilter] = useState<ApplicationType | "">("");

  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<ApplicationItem | null>(null);
  const [org, setOrg] = useState("");
  const [title, setTitle] = useState("");
  const [appType, setAppType] = useState<ApplicationType>("PRIVATE_JOB");
  const [appStatus, setAppStatus] = useState<ApplicationStatus>("INTERESTED");
  const [appUrl, setAppUrl] = useState("");
  const [deadline, setDeadline] = useState("");
  const [feeDeadline, setFeeDeadline] = useState("");
  const [examDate, setExamDate] = useState("");
  const [interviewDate, setInterviewDate] = useState("");
  const [refNo, setRefNo] = useState("");
  const [notes, setNotes] = useState("");
  const [resumeId, setResumeId] = useState("");
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [listRes, sumRes] = await Promise.all([
        careerosApi.getApplications({
          search: search || undefined,
          status: statusFilter || undefined,
          application_type: typeFilter || undefined,
          limit: 50,
        }),
        careerosApi.getApplicationSummary(),
      ]);
      setItems(listRes.items);
      setSummary(sumRes);
      careerosApi.getResumes().then((r) => setResumes(r.items)).catch(() => {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load applications.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, typeFilter]);

  useEffect(() => {
    const t = setTimeout(() => void loadData(), 150);
    return () => clearTimeout(t);
  }, [loadData]);

  const openCreate = () => {
    setEditing(null);
    setOrg("");
    setTitle("");
    setAppType("PRIVATE_JOB");
    setAppStatus("INTERESTED");
    setAppUrl("");
    setDeadline("");
    setFeeDeadline("");
    setExamDate("");
    setInterviewDate("");
    setRefNo("");
    setNotes("");
    setResumeId(resumes.find((r) => r.is_active)?.id ?? "");
    setShowForm(true);
  };

  const openEdit = (item: ApplicationItem) => {
    setEditing(item);
    setOrg(item.organization_snapshot);
    setTitle(item.title_snapshot);
    setAppType(item.application_type);
    setAppStatus(item.status);
    setAppUrl(item.source_url_snapshot ?? "");
    setDeadline(item.application_deadline ?? "");
    setFeeDeadline(item.fee_payment_deadline ?? "");
    setExamDate(item.exam_date ?? "");
    setInterviewDate(item.interview_date ?? "");
    setRefNo(item.application_reference ?? "");
    setNotes(item.notes ?? "");
    setResumeId(item.resume_id ?? "");
    setShowForm(true);
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      if (editing) {
        await careerosApi.updateApplication(editing.id, {
          organization: org.trim(),
          title: title.trim(),
          status: appStatus,
          application_deadline: deadline || null,
          fee_payment_deadline: feeDeadline || null,
          exam_date: examDate || null,
          interview_date: interviewDate || null,
          application_reference: refNo.trim() || null,
          notes: notes.trim() || null,
          resume_id: resumeId || null,
        });
      } else {
        await careerosApi.createApplication({
          organization: org.trim(),
          title: title.trim(),
          application_type: appType,
          status: appStatus,
          application_url: appUrl.trim() || null,
          application_deadline: deadline || null,
          fee_payment_deadline: feeDeadline || null,
          exam_date: examDate || null,
          interview_date: interviewDate || null,
          application_reference: refNo.trim() || null,
          notes: notes.trim() || null,
          resume_id: resumeId || null,
        });
      }
      setShowForm(false);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save application.");
    }
  };

  const handleStatusChange = async (id: string, nextStatus: ApplicationStatus) => {
    setError(null);
    try {
      await careerosApi.updateApplication(id, { status: nextStatus });
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await careerosApi.deleteApplication(id);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete application.");
    }
  };

  const kpis = [
    { label: "Interested", value: summary?.interested ?? 0 },
    { label: "Ready to Apply", value: summary?.ready_to_apply ?? 0 },
    { label: "Applied / Submitted", value: summary?.applied_or_submitted ?? 0 },
    { label: "Upcoming Exams", value: summary?.upcoming_examinations ?? 0 },
    { label: "Upcoming Interviews", value: summary?.upcoming_interviews ?? 0 },
    { label: "Needs Attention", value: summary?.requiring_attention ?? 0 },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-emerald-900">
        <div className="flex items-start gap-2.5">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <p className="text-xs">
            <span className="font-semibold">Manual tracking only:</span> CAREEROS never submits
            applications or changes status to SUBMITTED automatically.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
        >
          <Plus className="h-3.5 w-3.5" />
          Add Application
        </button>
      </div>

      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {kpis.map((k) => (
          <Card key={k.label} className="p-4">
            <div className="text-[11px] font-medium text-slate-500">{k.label}</div>
            <div className="mt-1.5 text-xl font-semibold text-slate-900 tabular-nums">
              {k.value}
            </div>
          </Card>
        ))}
      </div>

      {/* Filters */}
      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <div className="relative md:col-span-6">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search title, organization, reference..."
              className="w-full rounded-lg border border-border bg-surface py-2 pl-9 pr-3 text-xs focus:border-brand focus:outline-none"
            />
          </div>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value as ApplicationType | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs md:col-span-3"
          >
            <option value="">All Types</option>
            <option value="PRIVATE_JOB">Private Job</option>
            <option value="GOVERNMENT_JOB">Government Job</option>
            <option value="GOVERNMENT_EXAM">Government Exam</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as ApplicationStatus | "")}
            className="rounded-lg border border-border bg-surface px-3 py-2 text-xs md:col-span-3"
          >
            <option value="">All Statuses</option>
            {STATUS_OPTIONS.map((st) => (
              <option key={st} value={st}>
                {formatEnumLabel(st)}
              </option>
            ))}
          </select>
        </div>
      </Card>

      {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}

      {/* Add/Edit Modal */}
      {showForm && (
        <Card className="p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h3 className="text-sm font-semibold text-slate-900">
              {editing ? "Edit Application" : "Add Manual Application"}
            </h3>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="rounded p-1 text-slate-500 hover:bg-slate-100"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <form onSubmit={handleSave} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="text-xs font-medium text-slate-700">Organization *</label>
              <input className={INPUT_CLS} required value={org} onChange={(e) => setOrg(e.target.value)} />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-medium text-slate-700">Title / Examination *</label>
              <input className={INPUT_CLS} required value={title} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Type</label>
              <select
                className={INPUT_CLS}
                disabled={Boolean(editing)}
                value={appType}
                onChange={(e) => setAppType(e.target.value as ApplicationType)}
              >
                <option value="PRIVATE_JOB">Private Job</option>
                <option value="GOVERNMENT_JOB">Government Job</option>
                <option value="GOVERNMENT_EXAM">Government Exam</option>
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Status</label>
              <select
                className={INPUT_CLS}
                value={appStatus}
                onChange={(e) => setAppStatus(e.target.value as ApplicationStatus)}
              >
                {STATUS_OPTIONS.map((st) => (
                  <option key={st} value={st}>
                    {formatEnumLabel(st)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Reference No.</label>
              <input className={INPUT_CLS} value={refNo} onChange={(e) => setRefNo(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Application Deadline</label>
              <input type="date" className={INPUT_CLS} value={deadline} onChange={(e) => setDeadline(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Fee Deadline</label>
              <input type="date" className={INPUT_CLS} value={feeDeadline} onChange={(e) => setFeeDeadline(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Exam Date</label>
              <input type="date" className={INPUT_CLS} value={examDate} onChange={(e) => setExamDate(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Interview Date</label>
              <input type="date" className={INPUT_CLS} value={interviewDate} onChange={(e) => setInterviewDate(e.target.value)} />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-medium text-slate-700">Application URL</label>
              <input className={INPUT_CLS} value={appUrl} onChange={(e) => setAppUrl(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700">Resume Version</label>
              <select
                className={INPUT_CLS}
                value={resumeId}
                onChange={(e) => setResumeId(e.target.value)}
              >
                <option value="">None linked</option>
                {resumes.map((r) => (
                  <option key={r.id} value={r.id}>
                    v{r.version_number} · {r.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-medium text-slate-700">Notes</label>
              <textarea className={INPUT_CLS} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
            </div>
            <div className="flex justify-end gap-2 sm:col-span-3">
              <button
                type="button"
                onClick={() => setShowForm(false)}
                className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-slate-600"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
              >
                Save Application
              </button>
            </div>
          </form>
        </Card>
      )}

      <Card>
        <CardHeader title="Tracked Applications" description={`${items.length} shown`} />
        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-10 w-full" />
            <SkeletonBlock className="h-10 w-full" />
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            title="No applications tracked yet"
            description="Click 'Add Application' above to track private jobs, government jobs, or competitive exams manually with deadlines, reference numbers, and notes."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase text-slate-500">
                <tr>
                  <th className="px-5 py-3">Role / Exam</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Deadline</th>
                  <th className="px-4 py-3">Exam / Interview</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((item) => (
                  <tr key={item.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3">
                      <div className="font-medium text-slate-900">{item.title_snapshot}</div>
                      <div className="text-[11px] text-slate-500">
                        {item.organization_snapshot}
                        {item.application_reference ? ` · Ref: ${item.application_reference}` : ""}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone="neutral">{formatEnumLabel(item.application_type)}</Badge>
                    </td>
                    <td className="px-4 py-3">
                      <select
                        aria-label={`Status for ${item.title_snapshot}`}
                        value={item.status}
                        onChange={(e) =>
                          void handleStatusChange(item.id, e.target.value as ApplicationStatus)
                        }
                        className="rounded border border-border bg-white px-2 py-1 text-[11px] font-medium text-slate-700"
                      >
                        {STATUS_OPTIONS.map((st) => (
                          <option key={st} value={st}>
                            {formatEnumLabel(st)}
                          </option>
                        ))}
                      </select>
                      <div className="mt-1">
                        <Badge tone={STATUS_TONE[item.status] || "slate"}>
                          {formatEnumLabel(item.status)}
                        </Badge>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-700">{item.application_deadline || "—"}</td>
                    <td className="px-4 py-3 text-slate-600">
                      {item.exam_date || item.interview_date || "—"}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => openEdit(item)}
                          className="text-xs font-medium text-brand hover:underline"
                        >
                          Edit
                        </button>
                        {item.source_url_snapshot && (
                          <a
                            href={item.source_url_snapshot}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-slate-500 hover:text-slate-800"
                            aria-label="Open link"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleDelete(item.id)}
                          className="text-slate-400 hover:text-rose-600"
                          aria-label="Delete application"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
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
