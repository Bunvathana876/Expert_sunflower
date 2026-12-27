import type React from "react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Sliders,
  CheckCircle2,
  Clock,
  AlertCircle,
  Loader2,
  History,
  Zap,
  FlaskConical,
  Play,
  RotateCcw,
  Search,
  ArrowUp,
  ArrowDown,
  Minus,
} from "lucide-react";
import { useRulesets, useActivateRuleset, useSimulateRuleset } from "../hooks";
import { useAuth } from "@/features/auth/context";
import { useSymptomsGrouped } from "@/features/diagnosis/hooks";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import type { Answer, RulesetItem, RulesetParamOverrides, RulesetRankDelta } from "@/types/api";

interface SimParamState {
  lambda_absent: number;
  min_confidence: number;
  pathognomonic_floor: number;
  required_missing_penalty: number;
}

const DEFAULT_PARAMS: SimParamState = {
  lambda_absent: 0.5,
  min_confidence: 0.35,
  pathognomonic_floor: 0.85,
  required_missing_penalty: 0.25,
};

function extractParams(raw: Record<string, unknown> | undefined): SimParamState {
  const num = (key: keyof SimParamState, fallback: number): number => {
    const v = raw?.[key];
    return typeof v === "number" && Number.isFinite(v) ? v : fallback;
  };
  return {
    lambda_absent: num("lambda_absent", DEFAULT_PARAMS.lambda_absent),
    min_confidence: num("min_confidence", DEFAULT_PARAMS.min_confidence),
    pathognomonic_floor: num("pathognomonic_floor", DEFAULT_PARAMS.pathognomonic_floor),
    required_missing_penalty: num(
      "required_missing_penalty",
      DEFAULT_PARAMS.required_missing_penalty,
    ),
  };
}

export function RulesetsPage(): React.JSX.Element {
  const { t, i18n } = useTranslation();
  const { hasPermission } = useAuth();
  const canActivate = hasPermission("ruleset:manage");

  const { data: rulesetsData, isLoading, isError } = useRulesets();
  const { data: groupedSymptoms } = useSymptomsGrouped();
  const activateMutation = useActivateRuleset();
  const simulateMutation = useSimulateRuleset();

  const [selectedRuleset, setSelectedRuleset] = useState<RulesetItem | null>(null);
  const [pendingActivateRuleset, setPendingActivateRuleset] = useState<RulesetItem | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Simulator state
  const [symptomSearch, setSymptomSearch] = useState("");
  const [simAnswers, setSimAnswers] = useState<Record<number, Answer>>({});
  const [customOverrides, setCustomOverrides] = useState<Partial<SimParamState>>({});
  const [simError, setSimError] = useState<string | null>(null);

  const rulesets = rulesetsData?.items ?? [];
  const activeRuleset = rulesets.find((r) => r.is_active) ?? null;
  const currentView = selectedRuleset ?? activeRuleset ?? rulesets[0] ?? null;

  const baseParams = useMemo(() => extractParams(currentView?.params), [currentView]);
  const effectiveParams: SimParamState = {
    lambda_absent: customOverrides.lambda_absent ?? baseParams.lambda_absent,
    min_confidence: customOverrides.min_confidence ?? baseParams.min_confidence,
    pathognomonic_floor: customOverrides.pathognomonic_floor ?? baseParams.pathognomonic_floor,
    required_missing_penalty:
      customOverrides.required_missing_penalty ?? baseParams.required_missing_penalty,
  };

  const selectedCount = Object.keys(simAnswers).length;

  const filteredGroups = useMemo(() => {
    const groups = groupedSymptoms ?? [];
    const q = symptomSearch.trim().toLowerCase();
    if (!q) return groups;
    return groups
      .map((g) => ({
        category: g.category,
        symptoms: g.symptoms.filter(
          (s) => s.label.toLowerCase().includes(q) || s.code.toLowerCase().includes(q),
        ),
      }))
      .filter((g) => g.symptoms.length > 0);
  }, [groupedSymptoms, symptomSearch]);

  const handleSelectRuleset = (r: RulesetItem) => {
    setSelectedRuleset(r);
    setCustomOverrides({});
    simulateMutation.reset();
    setSimError(null);
  };

  const handleToggleAnswer = (symptomId: number, answer: "yes" | "no") => {
    setSimAnswers((prev) => {
      if (prev[symptomId] === answer) {
        const next: Record<number, Answer> = {};
        for (const [k, v] of Object.entries(prev)) {
          const id = Number(k);
          if (id !== symptomId) next[id] = v;
        }
        return next;
      }
      return { ...prev, [symptomId]: answer };
    });
  };

  const handleParamChange = (key: keyof SimParamState, value: number) => {
    setCustomOverrides((prev) => ({ ...prev, [key]: value }));
  };

  const handleRunSimulation = async () => {
    if (!currentView || selectedCount === 0) return;
    setSimError(null);
    const overrides: RulesetParamOverrides = {
      lambda_absent: effectiveParams.lambda_absent,
      min_confidence: effectiveParams.min_confidence,
      pathognomonic_floor: effectiveParams.pathognomonic_floor,
      required_missing_penalty: effectiveParams.required_missing_penalty,
    };
    const locale: "en" | "km" = i18n.language.startsWith("km") ? "km" : "en";
    try {
      await simulateMutation.mutateAsync({
        rulesetId: currentView.id,
        payload: {
          answers: simAnswers,
          locale,
          param_overrides: overrides,
        },
      });
    } catch (err: unknown) {
      setSimError(err instanceof Error ? err.message : t("admin.sim_error"));
    }
  };

  const handleConfirmActivate = async () => {
    if (!pendingActivateRuleset) return;
    setErrorMessage(null);
    try {
      await activateMutation.mutateAsync(pendingActivateRuleset.id);
      setPendingActivateRuleset(null);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : t("admin.rulesets_activate_error");
      setErrorMessage(msg);
    }
  };

  const renderDeltaBadge = (delta: RulesetRankDelta) => {
    switch (delta.status) {
      case "moved_up":
        return (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
            <ArrowUp className="w-3 h-3" aria-hidden="true" />
            +{delta.rank_change}
          </span>
        );
      case "moved_down":
        return (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-semibold text-amber-700 dark:text-amber-400 tabular-nums">
            <ArrowDown className="w-3 h-3" aria-hidden="true" />
            {delta.rank_change}
          </span>
        );
      case "added":
        return (
          <span className="inline-flex items-center rounded-full bg-sky-500/10 px-2 py-0.5 text-xs font-semibold text-sky-700 dark:text-sky-400">
            {t("admin.sim_status_added")}
          </span>
        );
      case "dropped":
        return (
          <span className="inline-flex items-center rounded-full bg-rose-500/10 px-2 py-0.5 text-xs font-semibold text-rose-700 dark:text-rose-400">
            {t("admin.sim_status_dropped")}
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1 rounded-full bg-slate-500/10 px-2 py-0.5 text-xs font-medium text-[var(--color-text-muted)]">
            <Minus className="w-3 h-3" aria-hidden="true" />
            {t("admin.sim_status_unchanged")}
          </span>
        );
    }
  };

  const simResult = simulateMutation.data;

  return (
    <div className="sf-admin-page max-w-7xl mx-auto">
      {/* Header */}
      <div className="sf-admin-page__header flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 mb-6">
        <div>
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-500/10 dark:bg-amber-400/10 flex items-center justify-center text-amber-600 dark:text-amber-400">
              <Sliders className="w-5 h-5" aria-hidden="true" />
            </div>
            <h1 className="sf-admin-page__title text-2xl font-bold tracking-tight">
              {t("admin.rulesets_title")}
            </h1>
          </div>
          <p className="sf-admin-page__desc text-sm text-[var(--color-text-muted)] mt-1">
            {t("admin.rulesets_subtitle")}
          </p>
        </div>
      </div>

      {errorMessage && (
        <div className="sf-alert sf-alert--danger flex items-center gap-2 mb-6" role="alert">
          <AlertCircle className="w-5 h-5 shrink-0" aria-hidden="true" />
          <span>{errorMessage}</span>
        </div>
      )}

      {isLoading ? (
        <div className="sf-card flex flex-col items-center justify-center py-16 text-center">
          <Loader2
            className="w-8 h-8 animate-spin text-amber-600 dark:text-amber-400"
            aria-hidden="true"
          />
          <p className="mt-3 text-sm font-medium text-[var(--color-text-muted)]">
            {t("common.loading")}
          </p>
        </div>
      ) : isError ? (
        <div className="sf-alert sf-alert--danger flex items-center gap-2" role="alert">
          <AlertCircle className="w-5 h-5 shrink-0" aria-hidden="true" />
          <span>{t("admin.rulesets_load_error")}</span>
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
            {/* Ruleset List */}
            <div className="sf-card p-0 overflow-hidden shadow-sm border border-[var(--color-border)]">
              <div className="flex items-center gap-2 px-5 py-4 border-b border-[var(--color-border)] bg-[var(--color-bg-subtle)]/50">
                <History className="w-4 h-4 text-amber-600" aria-hidden="true" />
                <h2 className="font-bold text-sm text-[var(--color-text)]">
                  {t("admin.rulesets_version_history")}
                </h2>
              </div>
              <div
                className="overflow-x-auto"
                role="region"
                aria-label={t("admin.rulesets_version_history")}
                tabIndex={0}
              >
                <table className="sf-table w-full">
                  <thead>
                    <tr>
                      <th
                        scope="col"
                        className="font-semibold text-xs uppercase tracking-wider text-[var(--color-text-muted)] py-3 px-4"
                      >
                        {t("admin.rulesets_col_version")}
                      </th>
                      <th
                        scope="col"
                        className="font-semibold text-xs uppercase tracking-wider text-[var(--color-text-muted)] py-3 px-4"
                      >
                        {t("admin.rulesets_col_algorithm")}
                      </th>
                      <th
                        scope="col"
                        className="font-semibold text-xs uppercase tracking-wider text-[var(--color-text-muted)] py-3 px-4"
                      >
                        {t("admin.rulesets_col_status")}
                      </th>
                      {canActivate && (
                        <th
                          scope="col"
                          className="font-semibold text-xs uppercase tracking-wider text-[var(--color-text-muted)] py-3 px-4 text-right"
                        >
                          {t("admin.rulesets_col_actions")}
                        </th>
                      )}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border-subtle)]">
                    {rulesets.map((r) => {
                      const isCurrent = currentView?.id === r.id;
                      return (
                        <tr
                          key={r.id}
                          className={`transition-colors cursor-pointer ${
                            isCurrent
                              ? "bg-amber-500/10 dark:bg-amber-400/10 font-medium"
                              : "hover:bg-[var(--color-bg-subtle)]"
                          }`}
                          onClick={() => handleSelectRuleset(r)}
                        >
                          <td className="py-3 px-4">
                            <span className="font-mono font-bold text-xs text-[var(--color-text)]">
                              {r.version}
                            </span>
                            {r.published_at && (
                              <div className="text-[11px] text-[var(--color-text-muted)] mt-0.5 tabular-nums">
                                {new Date(r.published_at).toLocaleDateString()}
                              </div>
                            )}
                          </td>
                          <td className="py-3 px-4 text-xs font-mono text-[var(--color-text-muted)]">
                            {r.algorithm}
                          </td>
                          <td className="py-3 px-4">
                            {r.is_active ? (
                              <span className="sf-badge sf-badge--success inline-flex items-center gap-1 text-xs px-2 py-0.5 font-medium rounded-full bg-amber-500/10 text-amber-600 dark:text-amber-400">
                                <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
                                <span>{t("admin.rulesets_status_active")}</span>
                              </span>
                            ) : (
                              <span className="sf-badge sf-badge--neutral inline-flex items-center gap-1 text-xs px-2 py-0.5 font-medium rounded-full bg-slate-500/10 text-slate-500">
                                <Clock className="w-3 h-3" aria-hidden="true" />
                                <span>{t("admin.rulesets_status_inactive")}</span>
                              </span>
                            )}
                          </td>
                          {canActivate && (
                            <td className="py-3 px-4 text-right whitespace-nowrap">
                              {!r.is_active && (
                                <button
                                  type="button"
                                  className="sf-btn sf-btn--outline-primary sf-btn--sm inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg border-amber-300 dark:border-amber-800 text-amber-700 dark:text-amber-400 hover:bg-amber-50 dark:hover:bg-amber-950/30"
                                  disabled={activateMutation.isPending}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setPendingActivateRuleset(r);
                                  }}
                                >
                                  <Zap className="w-3 h-3" aria-hidden="true" />
                                  <span>{t("admin.rulesets_btn_activate")}</span>
                                </button>
                              )}
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Ruleset Inspector & Diff */}
            {currentView && (
              <div className="sf-card p-6 shadow-sm border border-[var(--color-border)]">
                <div className="flex justify-between items-start mb-5 pb-4 border-b border-[var(--color-border)]">
                  <div>
                    <div className="flex items-center gap-2.5">
                      <h2 className="text-xl font-bold font-mono tracking-tight text-[var(--color-text)]">
                        {currentView.version}
                      </h2>
                      {currentView.is_active ? (
                        <span className="sf-badge sf-badge--success inline-flex items-center gap-1 text-xs px-2.5 py-0.5 font-semibold rounded-full bg-amber-500/10 text-amber-600 dark:text-amber-400">
                          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>{t("admin.rulesets_status_active")}</span>
                        </span>
                      ) : (
                        <span className="sf-badge sf-badge--neutral inline-flex items-center gap-1 text-xs px-2.5 py-0.5 font-medium rounded-full bg-slate-500/10 text-slate-500">
                          <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>{t("admin.rulesets_status_inactive")}</span>
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-[var(--color-text-muted)] mt-1.5 flex items-center gap-1.5">
                      <span>{t("admin.rulesets_algo_label")}:</span>
                      <code className="bg-slate-100 dark:bg-stone-800/80 px-2 py-0.5 rounded font-mono text-amber-600">
                        {currentView.algorithm}
                      </code>
                    </p>
                  </div>
                  {canActivate && !currentView.is_active && (
                    <button
                      type="button"
                      className="sf-btn sf-btn--primary sf-btn--sm inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold shadow-sm"
                      disabled={activateMutation.isPending}
                      onClick={() => setPendingActivateRuleset(currentView)}
                    >
                      <Zap className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>{t("admin.rulesets_btn_activate")}</span>
                    </button>
                  )}
                </div>

                <h3 className="text-sm font-bold text-[var(--color-text)] mb-3">
                  {t("admin.rulesets_parameters_title")}
                </h3>

                <div className="space-y-2.5">
                  {Object.entries(currentView.params).map(([key, val]) => {
                    const activeVal = activeRuleset?.params[key];
                    const hasChanged =
                      !currentView.is_active &&
                      activeRuleset &&
                      activeVal !== undefined &&
                      activeVal !== val;

                    return (
                      <div
                        key={key}
                        className={`flex justify-between items-center p-3 rounded-xl border transition-all ${
                          hasChanged
                            ? "bg-amber-500/10 border-amber-300 dark:border-amber-800"
                            : "bg-[var(--color-bg-subtle)]/70 border-[var(--color-border-subtle)]"
                        }`}
                      >
                        <div>
                          <span className="font-mono font-semibold text-xs text-[var(--color-text)]">
                            {key}
                          </span>
                          {hasChanged && (
                            <div className="text-[11px] text-amber-700 dark:text-amber-400 mt-0.5">
                              {t("admin.rulesets_active_val_was")}:{" "}
                              <code className="font-mono font-bold">{String(activeVal)}</code>
                            </div>
                          )}
                        </div>
                        <div className="font-mono font-bold text-sm text-[var(--color-text)] tabular-nums">
                          {String(val)}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {currentView.published_at && (
                  <div className="mt-6 pt-4 border-t border-[var(--color-border-subtle)] text-xs text-[var(--color-text-muted)] flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 opacity-60" aria-hidden="true" />
                    <span>
                      {t("admin.rulesets_published_meta", {
                        date: new Date(currentView.published_at).toLocaleString(),
                        author: currentView.published_by ?? t("admin.rulesets_author_system"),
                      })}
                    </span>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Interactive What-If Ruleset Simulator */}
          {currentView && (
            <section
              aria-labelledby="sim-section-heading"
              className="sf-card p-6 shadow-sm border border-[var(--color-border)]"
            >
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 mb-5 border-b border-[var(--color-border)]">
                <div className="flex items-start gap-3">
                  <div className="w-9 h-9 rounded-xl bg-amber-500/10 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
                    <FlaskConical className="w-5 h-5" aria-hidden="true" />
                  </div>
                  <div>
                    <h2
                      id="sim-section-heading"
                      className="text-lg font-bold text-[var(--color-text)]"
                    >
                      {t("admin.sim_title")}
                    </h2>
                    <p className="text-xs text-[var(--color-text-muted)] mt-0.5">
                      {t("admin.sim_subtitle")}
                    </p>
                  </div>
                </div>
                <span className="inline-flex items-center self-start sm:self-center gap-1.5 rounded-full bg-emerald-500/10 px-3 py-1 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                  {t("admin.sim_dry_run_badge")}
                </span>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
                {/* Left: Symptom Selector + Parameter Overrides */}
                <div className="lg:col-span-5 space-y-5">
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-[var(--color-text-muted)]">
                        {t("admin.sim_symptoms_label")}
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-medium text-amber-700 dark:text-amber-400 tabular-nums">
                          {t("admin.sim_selected_count", { count: selectedCount })}
                        </span>
                        {selectedCount > 0 && (
                          <button
                            type="button"
                            className="text-xs text-[var(--color-text-muted)] hover:text-[var(--color-text)] underline"
                            onClick={() => setSimAnswers({})}
                          >
                            {t("admin.sim_clear_symptoms")}
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="relative mb-2">
                      <Search
                        className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)]"
                        aria-hidden="true"
                      />
                      <input
                        type="search"
                        value={symptomSearch}
                        onChange={(e) => setSymptomSearch(e.target.value)}
                        placeholder={t("admin.sim_search_placeholder")}
                        className="sf-input w-full pl-9 text-sm"
                        aria-label={t("admin.sim_search_placeholder")}
                      />
                    </div>

                    <div className="max-h-60 overflow-y-auto rounded-xl border border-[var(--color-border-subtle)] bg-[var(--color-bg-subtle)]/40 divide-y divide-[var(--color-border-subtle)]">
                      {filteredGroups.map((group) => (
                        <div key={group.category.id} className="p-2.5">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--color-text-muted)] mb-1.5 px-1">
                            {group.category.label}
                          </div>
                          <div className="space-y-1">
                            {group.symptoms.map((sym) => {
                              const current = simAnswers[sym.id];
                              return (
                                <div
                                  key={sym.id}
                                  className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg hover:bg-[var(--color-surface)]"
                                >
                                  <span className="text-xs text-[var(--color-text)] leading-snug">
                                    {sym.label}
                                  </span>
                                  <div className="flex items-center gap-1 shrink-0">
                                    <button
                                      type="button"
                                      aria-pressed={current === "yes"}
                                      onClick={() => handleToggleAnswer(sym.id, "yes")}
                                      className={`px-2 py-0.5 rounded text-[11px] font-semibold border transition-colors ${
                                        current === "yes"
                                          ? "bg-emerald-600 text-white border-emerald-600"
                                          : "border-[var(--color-border)] text-[var(--color-text-muted)] hover:border-emerald-500"
                                      }`}
                                    >
                                      {t("admin.sim_answer_yes")}
                                    </button>
                                    <button
                                      type="button"
                                      aria-pressed={current === "no"}
                                      onClick={() => handleToggleAnswer(sym.id, "no")}
                                      className={`px-2 py-0.5 rounded text-[11px] font-semibold border transition-colors ${
                                        current === "no"
                                          ? "bg-rose-600 text-white border-rose-600"
                                          : "border-[var(--color-border)] text-[var(--color-text-muted)] hover:border-rose-500"
                                      }`}
                                    >
                                      {t("admin.sim_answer_no")}
                                    </button>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Parameter Override Sliders */}
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-[var(--color-text-muted)]">
                        {t("admin.sim_params_label")}
                      </span>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 text-xs text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                        onClick={() => setCustomOverrides({})}
                      >
                        <RotateCcw className="w-3 h-3" aria-hidden="true" />
                        <span>{t("admin.sim_reset_params")}</span>
                      </button>
                    </div>

                    <div className="space-y-3 rounded-xl border border-[var(--color-border-subtle)] bg-[var(--color-bg-subtle)]/40 p-3.5">
                      {(
                        [
                          { key: "lambda_absent", min: 0, max: 2, step: 0.05 },
                          { key: "min_confidence", min: 0, max: 1, step: 0.05 },
                          { key: "pathognomonic_floor", min: 0, max: 1, step: 0.05 },
                          { key: "required_missing_penalty", min: 0, max: 1, step: 0.05 },
                        ] as const
                      ).map(({ key, min, max, step }) => (
                        <label key={key} className="block">
                          <div className="flex justify-between text-xs mb-1">
                            <span className="font-mono font-semibold text-[var(--color-text)]">
                              {key}
                            </span>
                            <span className="font-mono font-bold text-amber-700 dark:text-amber-400 tabular-nums">
                              {effectiveParams[key].toFixed(2)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min={min}
                            max={max}
                            step={step}
                            value={effectiveParams[key]}
                            onChange={(e) => handleParamChange(key, Number(e.target.value))}
                            className="w-full accent-amber-600"
                          />
                        </label>
                      ))}
                    </div>
                  </div>

                  <div className="flex flex-col gap-2">
                    <button
                      type="button"
                      className="sf-btn sf-btn--primary w-full inline-flex items-center justify-center gap-2 py-2.5 text-sm font-semibold"
                      disabled={selectedCount === 0 || simulateMutation.isPending}
                      onClick={() => void handleRunSimulation()}
                    >
                      {simulateMutation.isPending ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                          <span>{t("admin.sim_running")}</span>
                        </>
                      ) : (
                        <>
                          <Play className="w-4 h-4" aria-hidden="true" />
                          <span>{t("admin.sim_run_btn")}</span>
                        </>
                      )}
                    </button>
                    {selectedCount === 0 && (
                      <p className="text-xs text-[var(--color-text-muted)] text-center">
                        {t("admin.sim_select_hint")}
                      </p>
                    )}
                  </div>
                </div>

                {/* Right: Comparison Results */}
                <div className="lg:col-span-7">
                  {simError && (
                    <div className="sf-alert sf-alert--danger flex items-center gap-2 mb-4" role="alert">
                      <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                      <span>{simError}</span>
                    </div>
                  )}

                  {!simResult ? (
                    <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-bg-subtle)]/30 p-10 text-center">
                      <FlaskConical
                        className="w-8 h-8 mx-auto text-[var(--color-text-muted)] opacity-60 mb-3"
                        aria-hidden="true"
                      />
                      <h3 className="text-sm font-bold text-[var(--color-text)] mb-1">
                        {t("admin.sim_empty_title")}
                      </h3>
                      <p className="text-xs text-[var(--color-text-muted)] max-w-md mx-auto">
                        {t("admin.sim_empty_desc")}
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-4">
                      {/* Summary Strip */}
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div className="rounded-xl border border-[var(--color-border-subtle)] bg-[var(--color-bg-subtle)]/50 p-3.5">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--color-text-muted)]">
                            {t("admin.sim_live_label")}
                          </div>
                          <div className="mt-1 flex items-baseline justify-between gap-2">
                            <span className="font-mono font-bold text-sm text-[var(--color-text)]">
                              {simResult.active_ruleset_version}
                            </span>
                            <span className="text-xs font-medium text-[var(--color-text-muted)] tabular-nums">
                              {t("admin.sim_matches_count", {
                                count: simResult.active_results.length,
                              })}
                            </span>
                          </div>
                        </div>

                        <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3.5">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400">
                            {t("admin.sim_candidate_label")}
                          </div>
                          <div className="mt-1 flex items-baseline justify-between gap-2">
                            <span className="font-mono font-bold text-sm text-[var(--color-text)]">
                              {simResult.simulated_ruleset_version}
                            </span>
                            <span className="text-xs font-medium text-amber-700 dark:text-amber-400 tabular-nums">
                              {t("admin.sim_matches_count", {
                                count: simResult.simulated_results.length,
                              })}
                            </span>
                          </div>
                        </div>
                      </div>

                      {simResult.rank_deltas.length === 0 ? (
                        <div className="rounded-xl border border-[var(--color-border-subtle)] p-6 text-center text-sm text-[var(--color-text-muted)]">
                          {t("admin.sim_no_deltas")}
                        </div>
                      ) : (
                        <div
                          className="overflow-x-auto rounded-xl border border-[var(--color-border)]"
                          role="region"
                          aria-label={t("admin.sim_title")}
                          tabIndex={0}
                        >
                          <table className="sf-table w-full">
                            <thead>
                              <tr>
                                <th
                                  scope="col"
                                  className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)] py-2.5 px-3"
                                >
                                  {t("admin.sim_col_disease")}
                                </th>
                                <th
                                  scope="col"
                                  className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)] py-2.5 px-3 text-right"
                                >
                                  {t("admin.sim_col_active")}
                                </th>
                                <th
                                  scope="col"
                                  className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)] py-2.5 px-3 text-right"
                                >
                                  {t("admin.sim_col_simulated")}
                                </th>
                                <th
                                  scope="col"
                                  className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)] py-2.5 px-3 text-right"
                                >
                                  {t("admin.sim_col_delta")}
                                </th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[var(--color-border-subtle)]">
                              {simResult.rank_deltas.map((delta) => (
                                <tr key={delta.disease.slug}>
                                  <td className="py-2.5 px-3 text-sm font-medium text-[var(--color-text)]">
                                    {delta.disease.name}
                                  </td>
                                  <td className="py-2.5 px-3 text-right font-mono text-xs text-[var(--color-text-muted)] tabular-nums">
                                    {delta.active_rank !== null && delta.active_score !== null
                                      ? `#${delta.active_rank} (${Math.round(delta.active_score * 100)}%)`
                                      : "—"}
                                  </td>
                                  <td className="py-2.5 px-3 text-right font-mono text-xs font-semibold text-[var(--color-text)] tabular-nums">
                                    {delta.simulated_rank !== null &&
                                    delta.simulated_score !== null
                                      ? `#${delta.simulated_rank} (${Math.round(delta.simulated_score * 100)}%)`
                                      : "—"}
                                  </td>
                                  <td className="py-2.5 px-3 text-right whitespace-nowrap">
                                    {renderDeltaBadge(delta)}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </section>
          )}
        </div>
      )}

      {/* Confirmation Dialog */}
      <ConfirmDialog
        isOpen={Boolean(pendingActivateRuleset)}
        title={t("admin.rulesets_activate_confirm_title")}
        message={t("admin.rulesets_activate_confirm_message", {
          version: pendingActivateRuleset?.version ?? "",
        })}
        confirmLabel={t("admin.rulesets_btn_activate")}
        cancelLabel={t("common.cancel")}
        variant="warning"
        isLoading={activateMutation.isPending}
        onConfirm={() => void handleConfirmActivate()}
        onCancel={() => setPendingActivateRuleset(null)}
      />
    </div>
  );
}
