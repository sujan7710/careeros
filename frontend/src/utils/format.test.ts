import { describe, expect, it } from "vitest";
import { formatEnumLabel, formatINRAnnual, formatToIST } from "./format";

describe("format utilities", () => {
  it("keeps PAY_NOT_DISCLOSED explicit and never invents salary", () => {
    expect(formatINRAnnual(null, null, "PAY_NOT_DISCLOSED")).toBe("Not disclosed");
    expect(formatINRAnnual(null, null, "UNKNOWN")).toBe("Unknown");
  });

  it("formats disclosed INR annual compensation in LPA", () => {
    expect(formatINRAnnual(600000, 900000, "DISCLOSED")).toBe("₹6 LPA – ₹9 LPA");
    expect(formatINRAnnual(1250000, null, "DISCLOSED")).toBe("₹12.5 LPA");
  });

  it("formats UTC ISO timestamps cleanly to IST", () => {
    const formatted = formatToIST("2026-12-25T12:00:00Z", true);
    expect(formatted).toContain("2026");
    expect(formatted).toContain("5:30");
    expect(formatToIST(null)).toBe("—");
  });

  it("formats enum labels for human readability", () => {
    expect(formatEnumLabel("COMPETITIVE_EXAM")).toBe("Competitive Exam");
    expect(formatEnumLabel(null)).toBe("—");
  });
});

