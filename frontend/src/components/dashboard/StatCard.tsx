import type { LucideIcon } from "lucide-react";
import { Card } from "../ui/Card";
import { SkeletonBlock } from "../ui/Feedback";

interface StatCardProps {
  label: string;
  value: number | string;
  helper: string;
  icon: LucideIcon;
  loading?: boolean;
  accent?: "slate" | "blue" | "emerald" | "amber";
}

const ACCENT_CLASSES: Record<NonNullable<StatCardProps["accent"]>, string> = {
  slate: "bg-slate-100 text-slate-600",
  blue: "bg-blue-50 text-blue-700",
  emerald: "bg-emerald-50 text-emerald-700",
  amber: "bg-amber-50 text-amber-700",
};

export function StatCard({
  label,
  value,
  helper,
  icon: Icon,
  loading = false,
  accent = "slate",
}: StatCardProps) {
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <span className="text-xs font-medium text-slate-500">{label}</span>
        <div
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${ACCENT_CLASSES[accent]}`}
        >
          <Icon className="h-4 w-4" strokeWidth={1.85} />
        </div>
      </div>
      {loading ? (
        <div className="mt-3 space-y-2">
          <SkeletonBlock className="h-7 w-16" />
          <SkeletonBlock className="h-3.5 w-28" />
        </div>
      ) : (
        <>
          <div className="mt-2.5 text-2xl font-semibold tracking-tight text-slate-900 tabular-nums">
            {value}
          </div>
          <p className="mt-1 text-xs text-slate-500">{helper}</p>
        </>
      )}
    </Card>
  );
}

