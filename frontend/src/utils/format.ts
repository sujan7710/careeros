import type { OpportunityCategory } from "../types/api";

export const DISPLAY_TIMEZONE = import.meta.env.VITE_DISPLAY_TIMEZONE || "Asia/Kolkata";

export function formatToIST(utcIso: string | null | undefined, withTime = true): string {
  if (!utcIso) return "—";
  const date = new Date(utcIso);
  if (Number.isNaN(date.getTime())) return "—";

  const options: Intl.DateTimeFormatOptions = {
    timeZone: DISPLAY_TIMEZONE,
    day: "2-digit",
    month: "short",
    year: "numeric",
    ...(withTime
      ? {
          hour: "2-digit",
          minute: "2-digit",
          hour12: true,
        }
      : {}),
  };

  return new Intl.DateTimeFormat("en-IN", options).format(date);
}

export function formatINRAnnual(
  minVal: string | number | null | undefined,
  maxVal?: string | number | null | undefined,
  payStatus?: string
): string {
  if (payStatus === "PAY_NOT_DISCLOSED") return "Not disclosed";
  if (minVal == null && maxVal == null) return "Unknown";

  const fmt = (val: string | number) => {
    const num = Number(val);
    if (Number.isNaN(num)) return String(val);
    if (num >= 100000) {
      const lakhs = num / 100000;
      return `₹${lakhs % 1 === 0 ? lakhs.toFixed(0) : lakhs.toFixed(1)} LPA`;
    }
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: 0,
    }).format(num);
  };

  if (minVal != null && maxVal != null && Number(minVal) !== Number(maxVal)) {
    return `${fmt(minVal)} – ${fmt(maxVal)}`;
  }
  return fmt(minVal ?? maxVal!);
}

export const CATEGORY_LABELS: Record<OpportunityCategory, string> = {
  PRIVATE: "Private Sector",
  BANKING: "Banking",
  SSC: "SSC",
  PSU: "PSU",
  RAILWAYS: "Railways",
  TNPSC: "TNPSC",
  UPSC: "UPSC",
  CENTRAL_GOVT: "Central Govt",
};

export const GOV_CATEGORIES: OpportunityCategory[] = [
  "BANKING",
  "SSC",
  "PSU",
  "RAILWAYS",
  "TNPSC",
  "UPSC",
  "CENTRAL_GOVT",
];

export function formatEnumLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

