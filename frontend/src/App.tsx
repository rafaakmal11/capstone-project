import { lazy, Suspense, useEffect, useState } from "react";
import { useLiveTelemetry } from "./api/useLiveTelemetry";
import { AppHeader, type AppView, type ThemeMode } from "./components/AppHeader";
import { StateBanner } from "./components/StateBanner";
import { LiveMonitorPage } from "./pages/LiveMonitorPage";

const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

const THEME_STORAGE_KEY = "traffic-monitor-theme";

function readInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // Ignore storage access restrictions.
  }
  return "dark";
}

export function App() {
  const [activeView, setActiveView] = useState<AppView>("live");
  const [theme, setTheme] = useState<ThemeMode>(readInitialTheme);

  const { liveState, connectionState, connectionError, applyStateUpdate, reconnectNow } =
    useLiveTelemetry();

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage access restrictions.
    }
  }, [theme]);

  const handleToggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  };

  return (
    <div className="min-h-dvh flex flex-col">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <AppHeader
        activeView={activeView}
        onSelectView={setActiveView}
        theme={theme}
        onToggleTheme={handleToggleTheme}
        connectionState={connectionState}
        workerStatus={liveState?.status ?? "idle"}
      />

      <main
        id="main-content"
        tabIndex={-1}
        className="flex-1 w-full max-w-[1440px] mx-auto px-4 sm:px-6 pt-5 pb-24 sm:pb-8"
      >
        {activeView === "live" ? (
          <LiveMonitorPage
            liveState={liveState}
            connectionState={connectionState}
            connectionError={connectionError}
            onStateUpdate={applyStateUpdate}
            onReconnect={reconnectNow}
            onOpenSettings={() => setActiveView("settings")}
          />
        ) : (
          <Suspense
            fallback={
              <StateBanner
                variant="loading"
                title="Loading view"
                description="Preparing workspace components and chart modules."
              />
            }
          >
            {activeView === "analytics" ? (
              <AnalyticsPage
                activeSessionId={liveState?.session_id ?? null}
                currentConfig={liveState?.config ?? null}
                onGoToLive={() => setActiveView("live")}
              />
            ) : (
              <SettingsPage
                liveState={liveState}
                onStateUpdate={applyStateUpdate}
                onGoToLive={() => setActiveView("live")}
              />
            )}
          </Suspense>
        )}
      </main>
    </div>
  );
}

export default App;
