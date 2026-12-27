import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RulesetsPage } from "../pages/RulesetsPage";
import * as AdminHooks from "../hooks";
import * as DiagnosisHooks from "@/features/diagnosis/hooks";
import * as AuthHooks from "@/features/auth/context";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "en" },
  }),
}));

const MOCK_RULESETS = {
  items: [
    {
      id: 1,
      version: "v2026.01.0",
      algorithm: "weighted_normalized_v1",
      params: {
        lambda_absent: 0.5,
        min_confidence: 0.35,
        pathognomonic_floor: 0.85,
        required_missing_penalty: 0.25,
      },
      is_active: true,
      published_at: "2026-01-01T00:00:00Z",
      published_by: "admin",
    },
    {
      id: 2,
      version: "v2026.02.0-rc1",
      algorithm: "weighted_normalized_v1",
      params: {
        lambda_absent: 0.4,
        min_confidence: 0.25,
        pathognomonic_floor: 0.85,
        required_missing_penalty: 0.25,
      },
      is_active: false,
      published_at: null,
      published_by: null,
    },
  ],
};

const MOCK_SYMPTOMS = [
  {
    category: { id: 1, code: "leaf", sort_order: 1, label: "Leaves" },
    symptoms: [
      { id: 101, code: "yellow_spots", label: "Yellow leaf spots", is_environmental: false },
    ],
  },
];

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <RulesetsPage />
    </QueryClientProvider>,
  );
}

describe("RulesetsPage & What-If Simulator", () => {
  const mockSimulate = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(AdminHooks, "useRulesets").mockReturnValue({
      data: MOCK_RULESETS,
      isLoading: false,
      isError: false,
    } as unknown as ReturnType<typeof AdminHooks.useRulesets>);
    vi.spyOn(AdminHooks, "useActivateRuleset").mockReturnValue({
      mutateAsync: vi.fn(),
      isPending: false,
    } as unknown as ReturnType<typeof AdminHooks.useActivateRuleset>);
    vi.spyOn(DiagnosisHooks, "useSymptomsGrouped").mockReturnValue({
      data: MOCK_SYMPTOMS,
      isLoading: false,
      isError: false,
    } as unknown as ReturnType<typeof DiagnosisHooks.useSymptomsGrouped>);
  });

  it("hides Activate Version button for agronomists without ruleset:manage", () => {
    vi.spyOn(AuthHooks, "useAuth").mockReturnValue({
      hasPermission: (code: string) => code === "disease:update",
    } as unknown as ReturnType<typeof AuthHooks.useAuth>);
    vi.spyOn(AdminHooks, "useSimulateRuleset").mockReturnValue({
      mutateAsync: mockSimulate,
      reset: vi.fn(),
      isPending: false,
      data: undefined,
    } as unknown as ReturnType<typeof AdminHooks.useSimulateRuleset>);

    renderPage();

    expect(screen.getAllByText("v2026.01.0").length).toBeGreaterThan(0);
    expect(screen.queryByText("admin.rulesets_btn_activate")).not.toBeInTheDocument();
    expect(screen.getByText("admin.sim_title")).toBeInTheDocument();
  });

  it("runs a simulation and displays rank deltas", async () => {
    vi.spyOn(AuthHooks, "useAuth").mockReturnValue({
      hasPermission: () => true,
    } as unknown as ReturnType<typeof AuthHooks.useAuth>);
    mockSimulate.mockResolvedValue({
      active_ruleset_version: "v2026.01.0",
      simulated_ruleset_version: "v2026.01.0",
      active_params: MOCK_RULESETS.items[0]?.params,
      simulated_params: MOCK_RULESETS.items[0]?.params,
      active_outcome: "matched",
      simulated_outcome: "matched",
      active_results: [],
      simulated_results: [],
      rank_deltas: [],
    });

    vi.spyOn(AdminHooks, "useSimulateRuleset").mockReturnValue({
      mutateAsync: mockSimulate,
      reset: vi.fn(),
      isPending: false,
      data: {
        active_ruleset_version: "v2026.01.0",
        simulated_ruleset_version: "v2026.02.0-rc1",
        active_params: { min_confidence: 0.35 },
        simulated_params: { min_confidence: 0.25 },
        active_outcome: "matched",
        simulated_outcome: "matched",
        active_results: [],
        simulated_results: [],
        rank_deltas: [
          {
            disease: { id: 1, slug: "downy-mildew", name: "Downy Mildew" },
            active_rank: 2,
            simulated_rank: 1,
            rank_change: 1,
            status: "moved_up",
            active_score: 0.65,
            simulated_score: 0.82,
            active_confidence: 0.45,
            simulated_confidence: 0.6,
          },
        ],
      },
    } as unknown as ReturnType<typeof AdminHooks.useSimulateRuleset>);

    renderPage();

    // Admin sees Activate button for inactive version
    expect(screen.getByText("admin.rulesets_btn_activate")).toBeInTheDocument();

    // Select symptom and click Run Simulation
    fireEvent.click(screen.getByRole("button", { name: "admin.sim_answer_yes" }));
    fireEvent.click(screen.getByRole("button", { name: /admin.sim_run_btn/i }));

    await waitFor(() => {
      expect(mockSimulate).toHaveBeenCalledWith(
        expect.objectContaining({
          rulesetId: 1,
          payload: expect.objectContaining({
            answers: { 101: "yes" },
            locale: "en",
          }),
        }),
      );
    });

    // Rank delta result row is visible
    expect(screen.getByText("Downy Mildew")).toBeInTheDocument();
    expect(screen.getByText("+1")).toBeInTheDocument();
  });
});
