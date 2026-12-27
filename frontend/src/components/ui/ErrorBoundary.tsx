import React from "react";
import { AlertTriangle, Home, RotateCcw } from "lucide-react";
import i18n from "@/i18n";

interface ErrorBoundaryProps {
  children: React.ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  override componentDidCatch(error: Error, info: React.ErrorInfo): void {
    if (import.meta.env.DEV) {
      console.error("ErrorBoundary caught an error:", error, info.componentStack);
    }
  }

  private handleReload = (): void => {
    window.location.reload();
  };

  private handleGoHome = (): void => {
    this.setState({ hasError: false });
    window.location.assign("/");
  };

  override render(): React.ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <div className="min-h-screen flex items-center justify-center p-6 bg-[var(--color-bg)] text-[var(--color-text)]">
        <div
          role="alert"
          className="sf-glass-card max-w-md w-full p-8 text-center space-y-5 border border-[var(--color-border)] rounded-2xl shadow-lg"
        >
          <div className="w-14 h-14 rounded-2xl bg-amber-500/15 border border-amber-500/30 text-amber-700 dark:text-amber-400 flex items-center justify-center mx-auto">
            <AlertTriangle size={26} aria-hidden="true" />
          </div>

          <div className="space-y-2">
            <h1 className="text-xl font-bold tracking-tight text-[var(--color-text)]">
              {i18n.t("error_boundary.title")}
            </h1>
            <p className="text-sm text-[var(--color-text-muted)] leading-relaxed">
              {i18n.t("error_boundary.description")}
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
            <button
              type="button"
              onClick={this.handleReload}
              className="sf-btn sf-btn--primary sf-btn--sm"
            >
              <RotateCcw size={15} aria-hidden="true" />
              <span>{i18n.t("error_boundary.reload")}</span>
            </button>
            <button
              type="button"
              onClick={this.handleGoHome}
              className="sf-btn sf-btn--secondary sf-btn--sm"
            >
              <Home size={15} aria-hidden="true" />
              <span>{i18n.t("error_boundary.go_home")}</span>
            </button>
          </div>
        </div>
      </div>
    );
  }
}
