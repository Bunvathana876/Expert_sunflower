import { describe, it, expect } from "vitest";
import { buildCsvString, escapeCsvCell } from "../exportCsv";

describe("exportCsv", () => {
  it("prepends UTF-8 BOM and preserves Khmer Unicode text", () => {
    const csv = buildCsvString(["ជំងឺ", "កម្រិត"], [["ជំងឺផ្សិតស", 0.92]]);
    expect(csv.startsWith("\uFEFF")).toBe(true);
    expect(csv).toBe("\uFEFFជំងឺ,កម្រិត\r\nជំងឺផ្សិតស,0.92");
  });

  it("quotes cells containing commas, quotes, and newlines per RFC-4180", () => {
    expect(escapeCsvCell('Leaf "spot", severe')).toBe('"Leaf ""spot"", severe"');
    expect(escapeCsvCell("line1\nline2")).toBe('"line1\nline2"');
    expect(escapeCsvCell(null)).toBe("");
    expect(escapeCsvCell(undefined)).toBe("");
  });

  it("neutralizes spreadsheet formula injection characters", () => {
    expect(escapeCsvCell("=CMD('calc')")).toBe("'=CMD('calc')");
    expect(escapeCsvCell("+1+1")).toBe("'+1+1");
    expect(escapeCsvCell("-2+3")).toBe("'-2+3");
    expect(escapeCsvCell("@SUM(A1:A2)")).toBe("'@SUM(A1:A2)");
  });
});
