import type React from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { BookOpen, Compass, Home, Stethoscope } from "lucide-react";

export function NotFoundPage(): React.JSX.Element {
  const { t } = useTranslation();

  return (
    <div className="max-w-xl mx-auto my-12">
      <section className="sf-glass-card p-8 sm:p-10 text-center space-y-5 border border-[var(--color-border)] rounded-2xl shadow-lg">
        <div className="w-16 h-16 rounded-2xl bg-[var(--color-primary-subtle)] border border-[var(--color-secondary)]/30 text-[var(--color-primary)] flex items-center justify-center mx-auto">
          <Compass size={30} aria-hidden="true" />
        </div>

        <div className="space-y-2">
          <p className="font-mono text-xs font-semibold tracking-wider text-[var(--color-text-muted)] tabular-nums">
            404
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-[var(--color-text)]">
            {t("not_found.title")}
          </h1>
          <p className="text-sm text-[var(--color-text-muted)] max-w-md mx-auto leading-relaxed">
            {t("not_found.description")}
          </p>
        </div>

        <div className="flex flex-wrap items-center justify-center gap-2.5 pt-2">
          <Link to="/" className="sf-btn sf-btn--primary sf-btn--sm">
            <Home size={15} aria-hidden="true" />
            <span>{t("not_found.back_home")}</span>
          </Link>
          <Link to="/check" className="sf-btn sf-btn--secondary sf-btn--sm">
            <Stethoscope size={15} aria-hidden="true" />
            <span>{t("nav.check")}</span>
          </Link>
          <Link to="/diseases" className="sf-btn sf-btn--ghost sf-btn--sm">
            <BookOpen size={15} aria-hidden="true" />
            <span>{t("nav.diseases")}</span>
          </Link>
        </div>
      </section>
    </div>
  );
}
