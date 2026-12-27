import type { CategoryCount } from "../../types/api";
import { CATEGORY_LABELS } from "../../utils/format";

interface CategoryBreakdownChartProps {
  items: CategoryCount[];
}

export function CategoryBreakdownChart({ items }: CategoryBreakdownChartProps) {
  const maxCount = Math.max(...items.map((item) => item.count), 1);
  const total = items.reduce((acc, item) => acc + item.count, 0);

  return (
    <div className="space-y-3">
      {items.map((item) => {
        const widthPct = total > 0 ? Math.max((item.count / maxCount) * 100, item.count > 0 ? 4 : 0) : 0;
        const barColor = item.category === "PRIVATE" ? "bg-slate-800" : "bg-brand";
        return (
          <div key={item.category} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-slate-700">
                {CATEGORY_LABELS[item.category]}
              </span>
              <span className="font-medium text-slate-500 tabular-nums">{item.count}</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                style={{ width: `${widthPct}%` }}
              />
            </div>
          </div>
        );
      })}
      {total === 0 && (
        <p className="pt-2 text-xs text-slate-500">
          Category bars will populate automatically once verified opportunities are ingested.
        </p>
      )}
    </div>
  );
}

