import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { ResultPage } from "../pages/ResultPage";
import * as DiagnosisHooks from "../hooks";
import * as DiseaseHooks from "@/features/diseases/hooks";
import type { DiagnosisResponse } from "@/types/api";
import "@/i18n";

describe("ResultPage evidence match", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the rule score instead of the relative candidate share", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    vi.spyOn(DiagnosisHooks, "useSessionDetail").mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: false,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof DiagnosisHooks.useSessionDetail>);
    vi.spyOn(DiseaseHooks, "useDiseaseDetail").mockReturnValue({
      data: undefined,
      isLoading: false,
    } as unknown as ReturnType<typeof DiseaseHooks.useDiseaseDetail>);

    const result: DiagnosisResponse = {
      session_id: null,
      ruleset_version: "test",
      outcome: "matched",
      next_best_questions: [],
      feedback_prompt: null,
      results: [
        {
          rank: 1,
          disease: { id: 1, slug: "rust", name: "Rust" },
          score: 0.4,
          confidence: 1,
          evidence: { supporting: [], against: [], missing_key: [] },
        },
      ],
    };

    render(
      <MemoryRouter initialEntries={[{ pathname: "/check/result", state: { result } }]}>
        <Routes>
          <Route path="/check/result" element={<ResultPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(
      screen.getByText(/not the probability that the plant has that disease/i),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("progressbar").some((bar) => bar.getAttribute("aria-valuenow") === "40"),
    ).toBe(true);
  });
});
