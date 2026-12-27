import {
  CheckCircle2,
  Download,
  FileText,
  GitCompareArrows,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type {
  ParsedSectionItem,
  ResumeComparisonResponse,
  ResumeExtractionStatus,
  ResumeParsedResponse,
  ResumeSkillItem,
  ResumeSummary,
} from "../types/api";
import { formatToIST } from "../utils/format";

const EXTRACTION_TONE: Record<ResumeExtractionStatus, BadgeTone> = {
  SUCCESS: "green",
  PARTIAL: "amber",
  PENDING: "slate",
  FAILED: "red",
  OCR_REQUIRED: "amber",
};

const SKILL_STATUS_TONE: Record<string, BadgeTone> = {
  CONFIRMED: "green",
  PENDING: "amber",
  REJECTED: "red",
};

function formatBytes(bytes: number | null): string {
  if (!bytes) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ResumesPage() {
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Upload form
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [versionLabel, setVersionLabel] = useState("");
  const [activateOnUpload, setActivateOnUpload] = useState(true);
  const [uploading, setUploading] = useState(false);

  // Selection & detail state
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"skills" | "parsed" | "raw">("skills");
  const [parsed, setParsed] = useState<ResumeParsedResponse | null>(null);
  const [skills, setSkills] = useState<ResumeSkillItem[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

  // Comparison state
  const [leftId, setLeftId] = useState<string>("");
  const [rightId, setRightId] = useState<string>("");
  const [comparison, setComparison] = useState<ResumeComparisonResponse | null>(null);

  const loadResumes = useCallback(async (preferredId?: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await careerosApi.getResumes();
      setResumes(res.items);
      const nextId =
        preferredId && res.items.some((r) => r.id === preferredId)
          ? preferredId
          : selectedId && res.items.some((r) => r.id === selectedId)
          ? selectedId
          : res.items.find((r) => r.is_active)?.id ?? res.items[0]?.id ?? null;
      setSelectedId(nextId);
      if (res.items.length >= 2) {
        setLeftId((prev) => prev || res.items[0].id);
        setRightId((prev) => prev || res.items[1].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load resumes.");
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  useEffect(() => {
    void loadResumes();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadDetail = useCallback(async (resumeId: string) => {
    setDetailLoading(true);
    try {
      const [p, s] = await Promise.all([
        careerosApi.getResumeParsed(resumeId),
        careerosApi.getResumeSkills(resumeId),
      ]);
      setParsed(p);
      setSkills(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load resume details.");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    } else {
      setParsed(null);
      setSkills([]);
    }
  }, [selectedId, loadDetail]);

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please select a PDF resume file to upload.");
      return;
    }
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const created = await careerosApi.uploadResume({
        file,
        title: title.trim() || undefined,
        version_label: versionLabel.trim() || undefined,
        activate: activateOnUpload,
      });
      setFile(null);
      setTitle("");
      setVersionLabel("");
      setNotice(`Uploaded v${created.version_number} (${created.extraction_status}). Extracted skills await your confirmation.`);
      await loadResumes(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleActivate = async (id: string) => {
    setError(null);
    try {
      await careerosApi.activateResume(id);
      await loadResumes(id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to activate resume.");
    }
  };

  const handleReparse = async (id: string) => {
    setError(null);
    try {
      await careerosApi.reparseResume(id);
      await loadResumes(id);
      await loadDetail(id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reparse resume.");
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await careerosApi.deleteResume(id);
      setComparison(null);
      await loadResumes();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete resume.");
    }
  };

  const handleConfirmSkill = async (skillId: string) => {
    if (!selectedId) return;
    setError(null);
    try {
      await careerosApi.confirmResumeSkill(selectedId, skillId);
      await loadDetail(selectedId);
      await loadResumes(selectedId);
      setNotice("Skill confirmed and linked to your Candidate Profile.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to confirm skill.");
    }
  };

  const handleRejectSkill = async (skillId: string) => {
    if (!selectedId) return;
    setError(null);
    try {
      await careerosApi.rejectResumeSkill(selectedId, skillId);
      await loadDetail(selectedId);
      await loadResumes(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reject skill.");
    }
  };

  const handleCompare = async () => {
    if (!leftId || !rightId) return;
    setError(null);
    try {
      const cmp = await careerosApi.compareResumes(leftId, rightId);
      setComparison(cmp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    }
  };

  const selectedResume = resumes.find((r) => r.id === selectedId) ?? null;

  return (
    <div className="space-y-5">
      {/* Privacy & Review Notice */}
      <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-amber-900">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
        <p className="text-xs">
          <span className="font-semibold">Private storage &amp; explicit review:</span> Uploaded PDFs
          are stored privately behind authentication (never public URLs). Extracted skills stay{" "}
          <span className="font-semibold">PENDING</span> and are never added to your Candidate Profile
          until you confirm them. OCR is not enabled; scanned PDFs are marked{" "}
          <span className="font-semibold">OCR_REQUIRED</span>.
        </p>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadResumes()} />}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      {/* Upload Form */}
      <Card>
        <CardHeader
          title="Upload Resume (PDF)"
          description="Text-based PDFs up to 10 MB · SHA-256 duplicate detection"
        />
        <form onSubmit={handleUpload} className="grid grid-cols-1 gap-3 p-5 md:grid-cols-12">
          <div className="md:col-span-4">
            <label htmlFor="resume-file-input" className="text-xs font-medium text-slate-700">
              PDF File *
            </label>
            <input
              id="resume-file-input"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="mt-1 block w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-700 hover:file:bg-slate-200"
            />
          </div>
          <div className="md:col-span-3">
            <label htmlFor="resume-title-input" className="text-xs font-medium text-slate-700">
              Title
            </label>
            <input
              id="resume-title-input"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Backend SWE Resume"
              className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs focus:border-brand focus:outline-none"
            />
          </div>
          <div className="md:col-span-2">
            <label htmlFor="resume-version-input" className="text-xs font-medium text-slate-700">
              Version Label
            </label>
            <input
              id="resume-version-input"
              type="text"
              value={versionLabel}
              onChange={(e) => setVersionLabel(e.target.value)}
              placeholder="e.g. 2026-Q4"
              className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs focus:border-brand focus:outline-none"
            />
          </div>
          <div className="flex items-end justify-between gap-2 md:col-span-3">
            <label className="flex items-center gap-1.5 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={activateOnUpload}
                onChange={(e) => setActivateOnUpload(e.target.checked)}
                className="rounded border-slate-300"
              />
              Set active
            </label>
            <button
              type="submit"
              disabled={uploading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              <Upload className="h-3.5 w-3.5" />
              {uploading ? "Uploading..." : "Upload PDF"}
            </button>
          </div>
        </form>
      </Card>

      {/* Version History */}
      <Card>
        <CardHeader title="Resume Versions" description={`${resumes.length} stored`} />
        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-10 w-full" />
            <SkeletonBlock className="h-10 w-full" />
          </div>
        ) : resumes.length === 0 ? (
          <EmptyState
            icon={FileText}
            title="No resumes uploaded yet"
            description="Upload a text-based PDF resume above to inspect extracted sections, review normalized skills, and run explainable skill gap checks against opportunities."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase text-slate-500">
                <tr>
                  <th className="px-5 py-3">Version &amp; Title</th>
                  <th className="px-4 py-3">Extraction</th>
                  <th className="px-4 py-3">Skills</th>
                  <th className="px-4 py-3">Size / Pages</th>
                  <th className="px-4 py-3">Uploaded (IST)</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {resumes.map((r) => (
                  <tr
                    key={r.id}
                    onClick={() => setSelectedId(r.id)}
                    className={`cursor-pointer hover:bg-surface-subtle/60 ${
                      selectedId === r.id ? "bg-brand-soft/40" : ""
                    }`}
                  >
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">
                          v{r.version_number} · {r.title}
                        </span>
                        {r.is_active && <Badge tone="green">Active</Badge>}
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {r.file_name} {r.version_label ? `· ${r.version_label}` : ""}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={EXTRACTION_TONE[r.extraction_status]}>
                        {r.extraction_status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-700 tabular-nums">
                      {r.skill_counts.confirmed} confirmed · {r.skill_counts.pending} pending
                    </td>
                    <td className="px-4 py-3 text-slate-600 tabular-nums">
                      {formatBytes(r.byte_size)} · {r.page_count ?? "—"} p
                    </td>
                    <td className="px-4 py-3 text-slate-600">{formatToIST(r.created_at)}</td>
                    <td
                      className="px-5 py-3 text-right"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <div className="inline-flex items-center gap-2">
                        {!r.is_active && (
                          <button
                            type="button"
                            onClick={() => void handleActivate(r.id)}
                            className="text-xs font-medium text-brand hover:underline"
                          >
                            Set Active
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleReparse(r.id)}
                          className="text-slate-500 hover:text-slate-800"
                          aria-label={`Reparse ${r.title}`}
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                        </button>
                        <a
                          href={careerosApi.getResumeDownloadUrl(r.id)}
                          className="text-slate-500 hover:text-slate-800"
                          aria-label={`Download ${r.title}`}
                        >
                          <Download className="h-3.5 w-3.5" />
                        </a>
                        <button
                          type="button"
                          onClick={() => void handleDelete(r.id)}
                          className="text-slate-400 hover:text-rose-600"
                          aria-label={`Delete ${r.title}`}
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

      {/* Selected Resume Inspector */}
      {selectedResume && (
        <Card>
          <CardHeader
            title={`Inspector: v${selectedResume.version_number} · ${selectedResume.title}`}
            description={
              selectedResume.parser_version
                ? `Parser ${selectedResume.extraction_method} v${selectedResume.parser_version}`
                : undefined
            }
            action={
              <div className="flex items-center gap-1 rounded-lg bg-surface-subtle p-1">
                {(["skills", "parsed", "raw"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setActiveTab(tab)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium capitalize ${
                      activeTab === tab
                        ? "bg-surface text-slate-900 shadow-sm"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {tab === "skills" ? `Skill Review (${skills.length})` : tab === "parsed" ? "Parsed Sections" : "Raw Text"}
                  </button>
                ))}
              </div>
            }
          />
          <div className="p-5">
            {detailLoading ? (
              <SkeletonBlock className="h-32 w-full" />
            ) : activeTab === "skills" ? (
              skills.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No skills extracted from this resume.
                  {selectedResume.extraction_error ? ` Reason: ${selectedResume.extraction_error}` : ""}
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase text-slate-500">
                      <tr>
                        <th className="px-4 py-2.5">Skill</th>
                        <th className="px-4 py-2.5">Category</th>
                        <th className="px-4 py-2.5">Origin</th>
                        <th className="px-4 py-2.5">Evidence (Page)</th>
                        <th className="px-4 py-2.5">Status</th>
                        <th className="px-4 py-2.5 text-right">Review</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {skills.map((sk) => (
                        <tr key={sk.id}>
                          <td className="px-4 py-2.5">
                            <div className="font-medium text-slate-900">{sk.normalized_name}</div>
                            {sk.original_text !== sk.normalized_name && (
                              <div className="text-[11px] text-slate-500">
                                Raw: &quot;{sk.original_text}&quot;
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-2.5 text-slate-600">{sk.category}</td>
                          <td className="px-4 py-2.5">
                            <Badge tone={sk.is_explicit ? "blue" : "slate"}>
                              {sk.is_explicit ? "Explicit" : "Inferred"}
                            </Badge>
                          </td>
                          <td className="max-w-xs px-4 py-2.5 text-[11px] text-slate-600">
                            {sk.page_number ? <span className="font-medium">p.{sk.page_number}: </span> : null}
                            <span className="truncate">{sk.evidence_text || "—"}</span>
                          </td>
                          <td className="px-4 py-2.5">
                            <Badge tone={SKILL_STATUS_TONE[sk.confirmation_status]}>
                              {sk.confirmation_status}
                            </Badge>
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <div className="inline-flex items-center gap-1.5">
                              {sk.confirmation_status !== "CONFIRMED" && (
                                <button
                                  type="button"
                                  onClick={() => void handleConfirmSkill(sk.id)}
                                  className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-800 hover:bg-emerald-100"
                                >
                                  <CheckCircle2 className="h-3 w-3" />
                                  Confirm
                                </button>
                              )}
                              {sk.confirmation_status !== "REJECTED" && (
                                <button
                                  type="button"
                                  onClick={() => void handleRejectSkill(sk.id)}
                                  className="inline-flex items-center gap-1 rounded border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                                >
                                  <XCircle className="h-3 w-3" />
                                  Reject
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            ) : activeTab === "parsed" && parsed ? (
              <div className="space-y-4 text-xs">
                {(parsed.parsed_data.warnings?.length ?? 0) > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-800">
                    {parsed.parsed_data.warnings?.map((w, i) => (
                      <div key={i}>{w}</div>
                    ))}
                  </div>
                )}
                {parsed.parsed_data.contact && Object.keys(parsed.parsed_data.contact).length > 0 && (
                  <div>
                    <h4 className="mb-1.5 font-semibold text-slate-900">Contact</h4>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {Object.entries(parsed.parsed_data.contact).map(([k, v]) => (
                        <div key={k} className="rounded-lg border border-border p-2.5">
                          <span className="font-medium capitalize text-slate-700">{k}: </span>
                          <span className="text-slate-900">{v.value}</span>
                          <span className="ml-1.5 text-[11px] text-slate-400">(p.{v.page_number})</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                <ParsedSectionBlock title="Education" items={parsed.parsed_data.education} />
                <ParsedSectionBlock title="Work Experience" items={parsed.parsed_data.experience} />
                <ParsedSectionBlock title="Internships" items={parsed.parsed_data.internships} />
                <ParsedSectionBlock title="Projects" items={parsed.parsed_data.projects} />
                <ParsedSectionBlock title="Certifications" items={parsed.parsed_data.certifications} />
                <ParsedSectionBlock title="Achievements" items={parsed.parsed_data.achievements} />
              </div>
            ) : (
              <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-border bg-surface-subtle p-4 font-mono text-[11px] text-slate-700">
                {parsed?.extracted_text || parsed?.extraction_error || "No extracted text available."}
              </pre>
            )}
          </div>
        </Card>
      )}

      {/* Resume Comparison */}
      {resumes.length >= 2 && (
        <Card>
          <CardHeader
            title="Compare Resume Versions"
            description="Side-by-side comparison of extracted sections and non-rejected skills"
          />
          <div className="space-y-4 p-5">
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label className="text-xs font-medium text-slate-700">Left Version</label>
                <select
                  value={leftId}
                  onChange={(e) => setLeftId(e.target.value)}
                  className="mt-1 block rounded-lg border border-border bg-surface px-3 py-1.5 text-xs"
                >
                  {resumes.map((r) => (
                    <option key={r.id} value={r.id}>
                      v{r.version_number} · {r.title}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Right Version</label>
                <select
                  value={rightId}
                  onChange={(e) => setRightId(e.target.value)}
                  className="mt-1 block rounded-lg border border-border bg-surface px-3 py-1.5 text-xs"
                >
                  {resumes.map((r) => (
                    <option key={r.id} value={r.id}>
                      v{r.version_number} · {r.title}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                onClick={() => void handleCompare()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800"
              >
                <GitCompareArrows className="h-3.5 w-3.5" />
                Compare
              </button>
            </div>

            {comparison && (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="rounded-lg border border-border p-3">
                  <div className="mb-2 text-xs font-semibold text-slate-900">
                    Only in v{comparison.left.version_number} ({comparison.only_in_left.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {comparison.only_in_left.length === 0 ? (
                      <span className="text-xs text-slate-400">None</span>
                    ) : (
                      comparison.only_in_left.map((s) => (
                        <Badge key={s} tone="amber">
                          {s}
                        </Badge>
                      ))
                    )}
                  </div>
                </div>
                <div className="rounded-lg border border-border p-3">
                  <div className="mb-2 text-xs font-semibold text-slate-900">
                    Shared Skills ({comparison.shared_skills.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {comparison.shared_skills.length === 0 ? (
                      <span className="text-xs text-slate-400">None</span>
                    ) : (
                      comparison.shared_skills.map((s) => (
                        <Badge key={s} tone="green">
                          {s}
                        </Badge>
                      ))
                    )}
                  </div>
                </div>
                <div className="rounded-lg border border-border p-3">
                  <div className="mb-2 text-xs font-semibold text-slate-900">
                    Only in v{comparison.right.version_number} ({comparison.only_in_right.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {comparison.only_in_right.length === 0 ? (
                      <span className="text-xs text-slate-400">None</span>
                    ) : (
                      comparison.only_in_right.map((s) => (
                        <Badge key={s} tone="blue">
                          {s}
                        </Badge>
                      ))
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

function ParsedSectionBlock({
  title,
  items,
}: {
  title: string;
  items?: ParsedSectionItem[];
}) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <h4 className="mb-1.5 font-semibold text-slate-900">{title}</h4>
      <ul className="space-y-1.5">
        {items.map((it, i) => (
          <li key={i} className="rounded-lg border border-border bg-surface-subtle/50 px-3 py-2">
            <span className="text-slate-800">{it.text}</span>
            <span className="ml-2 text-[11px] text-slate-400">(p.{it.page_number})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

