import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LanguageToggle } from "@/components/ui/LanguageToggle";
import en from "@/locales/en.json";
import km from "@/locales/km.json";
import i18n from "../index";

function flattenKeys(obj: Record<string, unknown>, prefix = ""): string[] {
  const keys: string[] = [];
  for (const [key, value] of Object.entries(obj)) {
    const next = prefix ? `${prefix}.${key}` : key;
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      keys.push(...flattenKeys(value as Record<string, unknown>, next));
    } else {
      keys.push(next);
    }
  }
  return keys;
}

afterEach(async () => {
  cleanup();
  await i18n.changeLanguage("en");
});

describe("translations", () => {
  it("switches between English and Khmer and updates the document language", async () => {
    await i18n.changeLanguage("en");
    render(<LanguageToggle />);

    expect(i18n.t("nav.home")).toBe("Home");
    fireEvent.click(screen.getByRole("button", { name: "ប្ដូរទៅភាសាខ្មែរ" }));
    await waitFor(() => expect(i18n.t("nav.home")).toBe("ទំព័រដើម"));
    expect(document.documentElement.lang).toBe("km");

    fireEvent.click(screen.getByRole("button", { name: "Switch to English" }));
    await waitFor(() => expect(i18n.t("nav.home")).toBe("Home"));
    expect(document.documentElement.lang).toBe("en");
  });

  it("interpolates report text and falls back for missing keys", async () => {
    await i18n.changeLanguage("km");
    expect(i18n.t("report.share_text", { disease: "Rust", confidence: 85 })).toContain(
      "Rust (ភស្តុតាងត្រូវគ្នា 85%)",
    );
    expect(i18n.t("missing.key", { defaultValue: "Fallback" })).toBe("Fallback");
  });

  it("renders interpolated markup as text", async () => {
    await i18n.changeLanguage("en");
    const unsafeName = '<img src=x onerror="alert(1)">';
    const { container } = render(
      <p>{i18n.t("report.share_text", { disease: unsafeName, confidence: 85 })}</p>,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain(unsafeName);
  });

  it("maintains 100% key parity between en.json and km.json", () => {
    const enKeys = new Set(flattenKeys(en));
    const kmKeys = new Set(flattenKeys(km));

    const missingInKm = [...enKeys].filter((k) => !kmKeys.has(k)).sort();
    const missingInEn = [...kmKeys].filter((k) => !enKeys.has(k)).sort();

    expect(missingInKm).toEqual([]);
    expect(missingInEn).toEqual([]);
  });
});
