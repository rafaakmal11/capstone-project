import type { ReactNode } from "react";

interface StateBannerProps {
  variant: "loading" | "empty" | "error" | "warning";
  title: string;
  description: string;
  action?: ReactNode;
}

export function StateBanner({ variant, title, description, action }: StateBannerProps) {
  const borderStyle =
    variant === "error"
      ? "var(--state-congested-bar)"
      : variant === "warning"
        ? "var(--state-moderate-bar)"
        : "var(--border-control)";

  const bgStyle =
    variant === "error"
      ? "var(--state-congested-bg)"
      : variant === "warning"
        ? "var(--state-moderate-bg)"
        : "var(--bg-elevated)";

  const titleColor =
    variant === "error"
      ? "var(--state-congested-text)"
      : variant === "warning"
        ? "var(--state-moderate-text)"
        : "var(--text-primary)";

  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      aria-live={variant === "error" ? "assertive" : "polite"}
      className="flex flex-col gap-3 p-4 rounded-[4px] sm:flex-row sm:items-center sm:justify-between"
      style={{
        backgroundColor: bgStyle,
        borderLeft: `3px solid ${borderStyle}`,
        borderTop: "1px solid var(--border-subtle)",
        borderRight: "1px solid var(--border-subtle)",
        borderBottom: "1px solid var(--border-subtle)",
      }}
    >
      <div className="min-w-0">
        <p className="text-sm font-semibold m-0" style={{ color: titleColor }}>
          {title}
        </p>
        <p className="text-sm mt-1 m-0" style={{ color: "var(--text-secondary)" }}>
          {description}
        </p>
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
