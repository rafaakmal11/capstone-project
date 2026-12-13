import type { WsConnectionState } from "../api/useLiveTelemetry";
import type { WorkerStatus } from "../types/traffic";
import {
  AnalyticsBarsIcon,
  LiveCameraIcon,
  SlidersIcon,
  ThemeMoonIcon,
  ThemeSunIcon,
} from "./Icons";

export type AppView = "live" | "analytics" | "settings";
export type ThemeMode = "dark" | "light";

interface AppHeaderProps {
  activeView: AppView;
  onSelectView: (view: AppView) => void;
  theme: ThemeMode;
  onToggleTheme: () => void;
  connectionState: WsConnectionState;
  workerStatus: WorkerStatus;
}

const NAV_ITEMS: { id: AppView; label: string; mobileLabel: string }[] = [
  { id: "live", label: "Live Monitor", mobileLabel: "Live" },
  { id: "analytics", label: "Analytics", mobileLabel: "Analytics" },
  { id: "settings", label: "Settings", mobileLabel: "Settings" },
];

function renderNavIcon(id: AppView) {
  if (id === "live") return <LiveCameraIcon />;
  if (id === "analytics") return <AnalyticsBarsIcon />;
  return <SlidersIcon />;
}

export function AppHeader({
  activeView,
  onSelectView,
  theme,
  onToggleTheme,
  connectionState,
  workerStatus,
}: AppHeaderProps) {
  const statusLabel =
    connectionState === "disconnected"
      ? "Backend offline"
      : connectionState === "reconnecting"
        ? "Reconnecting"
        : workerStatus === "running"
          ? "Monitoring active"
          : workerStatus === "starting"
            ? "Starting stream"
            : workerStatus === "error"
              ? "Stream error"
              : workerStatus === "completed"
                ? "Clip finished"
                : "Standby";

  const statusColor =
    connectionState === "disconnected" || workerStatus === "error"
      ? "var(--state-congested-text)"
      : connectionState === "reconnecting" || workerStatus === "starting"
        ? "var(--state-moderate-text)"
        : workerStatus === "running"
          ? "var(--state-smooth-text)"
          : "var(--text-secondary)";

  const dotColor =
    connectionState === "disconnected" || workerStatus === "error"
      ? "var(--state-congested-bar)"
      : connectionState === "reconnecting" || workerStatus === "starting"
        ? "var(--state-moderate-bar)"
        : workerStatus === "running"
          ? "var(--state-smooth-bar)"
          : "var(--border-control)";

  return (
    <>
      <header
        className="sticky top-0 z-40 border-b"
        style={{
          backgroundColor: "var(--bg-panel)",
          borderColor: "var(--border-subtle)",
        }}
      >
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-3">
          <div className="flex items-center gap-6 min-w-0">
            <span className="text-base font-semibold tracking-tight whitespace-nowrap">
              Traffic Monitor
            </span>

            <nav aria-label="Primary navigation" className="hidden sm:flex items-center gap-1">
              {NAV_ITEMS.map((item) => {
                const isActive = activeView === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSelectView(item.id)}
                    aria-current={isActive ? "page" : undefined}
                    className="inline-flex items-center gap-2 px-3 min-h-[44px] text-sm border-b-2 transition-colors"
                    style={{
                      borderBottomColor: isActive ? "var(--accent-bg)" : "transparent",
                      color: isActive ? "var(--text-primary)" : "var(--text-secondary)",
                      fontWeight: isActive ? 600 : 500,
                    }}
                  >
                    {renderNavIcon(item.id)}
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <div
              className="inline-flex items-center gap-2 text-xs sm:text-sm font-medium px-2.5 py-1.5 rounded-[4px]"
              style={{
                backgroundColor: "var(--bg-elevated)",
                border: "1px solid var(--border-subtle)",
                color: statusColor,
              }}
              aria-live="polite"
            >
              <span
                aria-hidden="true"
                className="w-2 h-2 rounded-full shrink-0"
                style={{ backgroundColor: dotColor }}
              />
              <span className="whitespace-nowrap">{statusLabel}</span>
            </div>

            <button
              type="button"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              className="btn-secondary px-3 text-xs sm:text-sm"
            >
              {theme === "dark" ? <ThemeSunIcon /> : <ThemeMoonIcon />}
              <span className="hidden md:inline">{theme === "dark" ? "Light" : "Dark"}</span>
            </button>
          </div>
        </div>
      </header>

      <nav
        aria-label="Mobile navigation"
        className="sm:hidden fixed bottom-0 left-0 right-0 z-40 border-t grid grid-cols-3"
        style={{
          backgroundColor: "var(--bg-panel)",
          borderColor: "var(--border-subtle)",
          paddingBottom: "env(safe-area-inset-bottom)",
        }}
      >
        {NAV_ITEMS.map((item) => {
          const isActive = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectView(item.id)}
              aria-current={isActive ? "page" : undefined}
              className="flex flex-col items-center justify-center gap-1 min-h-[56px] text-xs border-t-2"
              style={{
                borderTopColor: isActive ? "var(--accent-bg)" : "transparent",
                color: isActive ? "var(--text-primary)" : "var(--text-secondary)",
                fontWeight: isActive ? 600 : 500,
              }}
            >
              {renderNavIcon(item.id)}
              <span>{item.mobileLabel}</span>
            </button>
          );
        })}
      </nav>
    </>
  );
}
