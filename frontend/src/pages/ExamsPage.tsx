import { CalendarClock, ExternalLink } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type { OpportunitySummary } from "../types/api";
import { CATEGORY_LABELS, formatToIST } from "../utils/format";

export function ExamsPage() {
  const [items, setItems] = useState<OpportunitySummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadExams = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await careerosApi.getOpportunities({
        opportunity_type: "COMPETITIVE_EXAM",
        limit: 50,
      });
      setItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load competitive exams.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadExams();
  }, [loadExams]);

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title="Competitive Examination Calendar"
          description="Application deadlines, fee deadlines, and examination dates are tracked independently"
        />
        {error && (
          <div className="p-5 pb-0">
            <ErrorBanner message={error} onRetry={() => void loadExams()} />
          </div>
        )}
        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-12 w-full" />
            <SkeletonBlock className="h-12 w-full" />
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={CalendarClock}
            title="No examination events tracked yet"
            description="Official exam schedules from UPSC, TNPSC, SSC, IBPS/SBI, Railways, and PSU recruitment calendars will populate here with distinct registration deadlines, admit-card releases, prelims/mains dates, and result announcements."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">Examination</th>
                  <th className="px-4 py-3">Body</th>
                  <th className="px-4 py-3">Application Deadline</th>
                  <th className="px-4 py-3">Fee Deadline</th>
                  <th className="px-4 py-3">Exam Date</th>
                  <th className="px-5 py-3 text-right">Official Link</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((exam) => (
                  <tr key={exam.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3.5 font-medium text-slate-900">{exam.title}</td>
                    <td className="px-4 py-3.5">
                      <Badge tone="blue">{CATEGORY_LABELS[exam.category]}</Badge>
                    </td>
                    <td className="px-4 py-3.5 text-slate-700">
                      {formatToIST(exam.application_deadline_at, false)}
                    </td>
                    <td className="px-4 py-3.5 text-slate-600">
                      {formatToIST(exam.fee_payment_deadline_at, false)}
                    </td>
                    <td className="px-4 py-3.5 font-medium text-slate-900">
                      {formatToIST(exam.exam_date_at, false)}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <a
                        href={exam.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 font-medium text-brand hover:text-brand-hover"
                      >
                        Calendar
                        <ExternalLink className="h-3 w-3" />
                      </a>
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

