import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, getCsvExportUrl } from "../api/client";
import { DownloadIcon } from "../components/Icons";
import { StateBanner } from "../components/StateBanner";
import type {
  AnalyticsSummary,
  PipelineConfig,
  SessionSummary,
} from "../types/traffic";

interface AnalyticsPageProps {
  activeSessionId: number | null;
  currentConfig: PipelineConfig | null;
  onGoToLive: () => void;
}

function formatShortTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function formatSessionDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString([], {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function AnalyticsPage({
  activeSessionId,
  currentConfig,
  onGoToLive,
}: AnalyticsPageProps) {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);

  const [selectedSessionId, setSelectedSessionId] = useState<string>("");
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);

  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const dateRangeInvalid = Boolean(startDate && endDate && startDate > endDate);

  const loadAnalytics = useCallback(
    async (silent = false) => {
      if (dateRangeInvalid) {
        setError("Start Date must be earlier than or equal to End Date.");
        setLoading(false);
        return;
      }
      if (!silent) setLoading(true);
      setError(null);
      try {
        const parsedSessionId = selectedSessionId ? Number(selectedSessionId) : null;
        const [sessionList, summaryData] = await Promise.all([
          api.listAnalyticsSessions({
            start_date: startDate || undefined,
            end_date: endDate || undefined,
            limit: 100,
          }),
          api.getAnalyticsSummary({
            session_id: parsedSessionId,
            start_date: startDate || undefined,
            end_date: endDate || undefined,
          }),
        ]);
        setSessions(sessionList);
        setSummary(summaryData);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load historical analytics.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [selectedSessionId, startDate, endDate, dateRangeInvalid]
  );

  useEffect(() => {
    void loadAnalytics(false);
  }, [loadAnalytics]);

  // Automatically poll every 5s when a live monitoring session is active.
  useEffect(() => {
    if (!activeSessionId || !autoRefresh || dateRangeInvalid) return;
    const id = window.setInterval(() => {
      void loadAnalytics(true);
    }, 5000);
    return () => window.clearInterval(id);
  }, [activeSessionId, autoRefresh, dateRangeInvalid, loadAnalytics]);

  const handleDeleteSession = async (sessionId: number) => {
    setDeletingId(sessionId);
    setError(null);
    try {
      await api.deleteAnalyticsSession(sessionId);
      setConfirmDeleteId(null);
      if (selectedSessionId === String(sessionId)) {
        setSelectedSessionId("");
      }
      await loadAnalytics(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete monitoring session.");
    } finally {
      setDeletingId(null);
    }
  };

  const handleClearFilters = () => {
    setSelectedSessionId("");
    setStartDate("");
    setEndDate("");
  };

  const csvUrl = getCsvExportUrl({
    session_id: selectedSessionId ? Number(selectedSessionId) : null,
    start_date: startDate || undefined,
    end_date: endDate || undefined,
  });

  const medThresh = currentConfig?.analysis.medium_threshold ?? 35;
  const highThresh = currentConfig?.analysis.high_threshold ?? 65;

  const timelineData = (summary?.timeline ?? []).map((pt) => ({
    ...pt,
    timeLabel: formatShortTime(pt.recorded_at),
  }));

  const categoryChartData = summary
    ? [
        { category: "Car", count: summary.by_category.car },
        { category: "Motorcycle", count: summary.by_category.motorcycle },
        { category: "Bus", count: summary.by_category.bus },
        { category: "Truck", count: summary.by_category.truck },
      ]
    : [];

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold m-0">Traffic History &amp; Analytics</h1>
          <p className="text-sm sm:text-base m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
            Review recorded monitoring sessions, compare vehicle counts and density trends, and download CSV reports.
          </p>
        </div>

        <a
          href={dateRangeInvalid ? undefined : csvUrl}
          aria-disabled={dateRangeInvalid}
          download
          className="btn-primary self-start sm:self-auto no-underline"
        >
          <DownloadIcon />
          <span>Download CSV Report</span>
        </a>
      </div>

      {/* Filter bar */}
      <section aria-label="Historical analytics filters" className="panel-surface p-4 sm:p-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[minmax(220px,1.5fr)_1fr_1fr_auto] gap-3.5 items-end">
          <div>
            <label htmlFor="analytics-session-select" className="block text-sm font-semibold mb-1.5">
              Monitoring Session
            </label>
            <select
              id="analytics-session-select"
              className="control-input"
              value={selectedSessionId}
              onChange={(e) => setSelectedSessionId(e.target.value)}
            >
              <option value="">All recorded sessions ({sessions.length})</option>
              {sessions.map((s) => (
                <option key={s.id} value={String(s.id)}>
                  #{s.id} {s.name} ({s.total_counted} vehicles)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="analytics-start-date" className="block text-sm font-semibold mb-1.5">
              Start Date (UTC)
            </label>
            <input
              id="analytics-start-date"
              type="date"
              aria-invalid={dateRangeInvalid}
              className="control-input"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <div>
            <label htmlFor="analytics-end-date" className="block text-sm font-semibold mb-1.5">
              End Date (UTC)
            </label>
            <input
              id="analytics-end-date"
              type="date"
              aria-invalid={dateRangeInvalid}
              className="control-input"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void loadAnalytics(false)}
              className="btn-secondary flex-1 sm:flex-none"
            >
              Refresh
            </button>
            {selectedSessionId || startDate || endDate ? (
              <button
                type="button"
                onClick={handleClearFilters}
                className="btn-secondary flex-1 sm:flex-none"
              >
                Reset Filter
              </button>
            ) : null}
          </div>
        </div>

        {activeSessionId ? (
          <div
            className="mt-3 pt-3 border-t flex flex-wrap items-center justify-between gap-2 text-sm"
            style={{ borderColor: "var(--border-subtle)" }}
          >
            <span style={{ color: "var(--state-smooth-text)" }}>
              Session #{activeSessionId} is currently running (new snapshots save every 5 seconds).
            </span>
            <label className="inline-flex items-center gap-2 min-h-[36px]">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
                className="w-4 h-4"
              />
              <span>Auto-refresh charts every 5s</span>
            </label>
          </div>
        ) : null}
      </section>

      {error ? (
        <StateBanner
          variant="error"
          title="Could not load analytics data"
          description={error}
          action={
            <button type="button" onClick={() => void loadAnalytics(false)} className="btn-primary">
              Retry
            </button>
          }
        />
      ) : null}

      {loading ? (
        <StateBanner
          variant="loading"
          title="Loading historical traffic records"
          description="Reading recorded sessions and periodic traffic snapshots from the local SQLite database."
        />
      ) : !summary || summary.total_snapshots === 0 ? (
        <StateBanner
          variant="empty"
          title="No recorded traffic snapshots yet"
          description={
            selectedSessionId || startDate || endDate
              ? "No snapshots match your current session or date filter. Reset the filter to view all sessions."
              : activeSessionId
                ? "Your live session just started. Wait about 5 seconds for the first periodic snapshot to save automatically."
                : "Start a monitoring session on Live Monitor to record vehicle counts and density history."
          }
          action={
            selectedSessionId || startDate || endDate ? (
              <button type="button" onClick={handleClearFilters} className="btn-primary">
                Reset Filter
              </button>
            ) : (
              <button type="button" onClick={onGoToLive} className="btn-primary">
                Go to Live Monitor
              </button>
            )
          }
        />
      ) : (
        <>
          {/* Summary metrics with larger, easier-to-read typography */}
          <section
            aria-label="Aggregated period metrics"
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
          >
            <div className="panel-surface p-5">
              <p className="text-sm font-medium m-0" style={{ color: "var(--text-secondary)" }}>
                Total Vehicles Counted
              </p>
              <p className="text-3xl font-bold font-mono-num m-0 mt-1.5">
                {summary.total_counted}
              </p>
              <p className="text-sm m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                Incoming {summary.incoming_count} | Outgoing {summary.outgoing_count}
              </p>
            </div>

            <div className="panel-surface p-5">
              <p className="text-sm font-medium m-0" style={{ color: "var(--text-secondary)" }}>
                Average Density Score
              </p>
              <p className="text-3xl font-bold font-mono-num m-0 mt-1.5">
                {summary.avg_density_score.toFixed(1)}
                <span className="text-sm font-normal ml-1.5" style={{ color: "var(--text-secondary)" }}>
                  / peak {summary.peak_density_score.toFixed(1)}
                </span>
              </p>
              <p className="text-sm m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                Avg area occupied {(summary.avg_occupancy_ratio * 100).toFixed(1)}%
              </p>
            </div>

            <div className="panel-surface p-5">
              <p className="text-sm font-medium m-0" style={{ color: "var(--text-secondary)" }}>
                Sessions Included
              </p>
              <p className="text-3xl font-bold font-mono-num m-0 mt-1.5">
                {summary.total_sessions}
              </p>
              <p className="text-sm m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                {summary.total_snapshots} saved data points
              </p>
            </div>

            <div className="panel-surface p-5">
              <p className="text-sm font-medium m-0" style={{ color: "var(--text-secondary)" }}>
                Most Frequent Vehicle
              </p>
              {(() => {
                const top = [...categoryChartData].sort((a, b) => b.count - a.count)[0];
                return (
                  <>
                    <p className="text-3xl font-bold m-0 mt-1.5">
                      {top && top.count > 0 ? top.category : "None"}
                    </p>
                    <p className="text-sm m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                      {top ? `${top.count} vehicles counted` : "0 vehicles counted"}
                    </p>
                  </>
                );
              })()}
            </div>
          </section>

          {/* Primary timeline charts */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <section className="panel-surface p-5">
              <h2 className="text-base font-semibold m-0">
                How many vehicles crossed the line over time?
              </h2>
              <p className="text-sm m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Incoming vs outgoing vehicle crossings in each 5-second recording interval
              </p>
              <div className="w-full h-[280px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={timelineData} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="timeLabel" tick={{ fill: "var(--chart-axis)", fontSize: 12 }} />
                    <YAxis allowDecimals={false} tick={{ fill: "var(--chart-axis)", fontSize: 12 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-panel)",
                        border: "1px solid var(--border-control)",
                        color: "var(--text-primary)",
                        fontSize: "13px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "13px" }} />
                    <Bar dataKey="interval_incoming_count" name="Incoming (IN)" stackId="dir" fill="var(--chart-in)" />
                    <Bar dataKey="interval_outgoing_count" name="Outgoing (OUT)" stackId="dir" fill="var(--chart-out)" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="panel-surface p-5">
              <h2 className="text-base font-semibold m-0">
                How did traffic density change over time?
              </h2>
              <p className="text-sm m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Rolling density score compared against Moderate ({medThresh}) and Congested ({highThresh}) thresholds
              </p>
              <div className="w-full h-[280px]">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={timelineData} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="timeLabel" tick={{ fill: "var(--chart-axis)", fontSize: 12 }} />
                    <YAxis domain={[0, 100]} tick={{ fill: "var(--chart-axis)", fontSize: 12 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-panel)",
                        border: "1px solid var(--border-control)",
                        color: "var(--text-primary)",
                        fontSize: "13px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "13px" }} />
                    <ReferenceLine y={medThresh} stroke="var(--state-moderate-bar)" strokeDasharray="4 4" />
                    <ReferenceLine y={highThresh} stroke="var(--state-congested-bar)" strokeDasharray="4 4" />
                    <Line
                      type="monotone"
                      dataKey="rolling_density_score"
                      name="Rolling Density"
                      stroke="var(--chart-density)"
                      strokeWidth={2.25}
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="smoothed_density_score"
                      name="EMA Density"
                      stroke="var(--chart-smoothed)"
                      strokeWidth={1.75}
                      strokeDasharray="4 3"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Condition distribution + vehicle category comparison */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <section className="panel-surface p-5">
              <h2 className="text-base font-semibold m-0">
                How much time was spent in each traffic condition?
              </h2>
              <p className="text-sm m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Share of all {summary.total_snapshots} saved intervals
              </p>
              <div className="flex flex-col gap-4">
                {summary.condition_distribution.map((item) => {
                  const barColor =
                    item.condition === "High / Congested"
                      ? "var(--state-congested-bar)"
                      : item.condition === "Medium / Moderate"
                        ? "var(--state-moderate-bar)"
                        : "var(--state-smooth-bar)";
                  const textColor =
                    item.condition === "High / Congested"
                      ? "var(--state-congested-text)"
                      : item.condition === "Medium / Moderate"
                        ? "var(--state-moderate-text)"
                        : "var(--state-smooth-text)";
                  return (
                    <div key={item.condition}>
                      <div className="flex items-center justify-between text-sm mb-1.5">
                        <span className="font-semibold" style={{ color: textColor }}>
                          {item.condition}
                        </span>
                        <span className="font-mono-num" style={{ color: "var(--text-secondary)" }}>
                          {item.count} intervals ({item.percentage.toFixed(1)}%)
                        </span>
                      </div>
                      <div
                        className="h-3.5 w-full rounded-[3px] overflow-hidden"
                        style={{ backgroundColor: "var(--bg-elevated)" }}
                      >
                        <div
                          className="h-full"
                          style={{ width: `${item.percentage}%`, backgroundColor: barColor }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="panel-surface p-5">
              <h2 className="text-base font-semibold m-0">
                Which vehicle types were counted the most?
              </h2>
              <p className="text-sm m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Total counted crossings grouped by vehicle category
              </p>
              <div className="w-full h-[230px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={categoryChartData} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="category" tick={{ fill: "var(--chart-axis)", fontSize: 13 }} />
                    <YAxis allowDecimals={false} tick={{ fill: "var(--chart-axis)", fontSize: 12 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-panel)",
                        border: "1px solid var(--border-control)",
                        color: "var(--text-primary)",
                        fontSize: "13px",
                      }}
                    />
                    <Bar dataKey="count" name="Vehicles Counted" fill="var(--chart-out)" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>
        </>
      )}

      {/* Recorded sessions table with 2-step safe delete */}
      {sessions.length > 0 ? (
        <section className="panel-surface p-5">
          <div className="flex items-baseline justify-between gap-2 mb-3">
            <h2 className="text-base font-semibold m-0">Recorded Monitoring Sessions</h2>
            <span className="text-sm font-mono-num" style={{ color: "var(--text-secondary)" }}>
              {sessions.length} {sessions.length === 1 ? "session" : "sessions"}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm border-collapse min-w-[740px]">
              <thead>
                <tr
                  className="text-left border-b"
                  style={{ color: "var(--text-secondary)", borderColor: "var(--border-subtle)" }}
                >
                  <th className="py-2.5 pr-3 font-semibold">Session</th>
                  <th className="py-2.5 pr-3 font-semibold">Video &amp; Model</th>
                  <th className="py-2.5 pr-3 font-semibold text-right">Counted (IN / OUT)</th>
                  <th className="py-2.5 pr-3 font-semibold text-right">Avg / Peak Density</th>
                  <th className="py-2.5 pr-3 font-semibold">Dominant Condition</th>
                  <th className="py-2.5 pr-3 font-semibold">Started</th>
                  <th className="py-2.5 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {sessions.map((s) => {
                  const isActive = s.id === activeSessionId;
                  const isFiltered = selectedSessionId === String(s.id);
                  const isConfirmingDelete = confirmDeleteId === s.id;

                  return (
                    <tr
                      key={s.id}
                      className="border-b last:border-b-0"
                      style={{ borderColor: "var(--border-subtle)" }}
                    >
                      <td className="py-3 pr-3">
                        <div className="font-semibold">
                          #{s.id} {s.name}
                        </div>
                        <div className="text-xs mt-0.5" style={{ color: "var(--text-secondary)" }}>
                          Status: {isActive ? "running (active)" : s.status}
                        </div>
                      </td>
                      <td className="py-3 pr-3 font-mono-num">
                        <div>{s.source_label}</div>
                        <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
                          {s.model_name}
                        </div>
                      </td>
                      <td className="py-3 pr-3 text-right font-mono-num">
                        <span className="font-bold text-base">{s.total_counted}</span>
                        <span className="text-xs ml-1.5" style={{ color: "var(--text-secondary)" }}>
                          ({s.incoming_count} / {s.outgoing_count})
                        </span>
                      </td>
                      <td className="py-3 pr-3 text-right font-mono-num">
                        {s.avg_density_score.toFixed(1)} / {s.peak_density_score.toFixed(1)}
                      </td>
                      <td className="py-3 pr-3 font-medium">{s.dominant_condition}</td>
                      <td className="py-3 pr-3 font-mono-num text-xs" style={{ color: "var(--text-secondary)" }}>
                        {formatSessionDate(s.started_at)}
                      </td>
                      <td className="py-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedSessionId(isFiltered ? "" : String(s.id))}
                            className="btn-secondary text-xs px-3"
                          >
                            {isFiltered ? "Show All" : "View Charts"}
                          </button>

                          {isConfirmingDelete ? (
                            <>
                              <button
                                type="button"
                                onClick={() => void handleDeleteSession(s.id)}
                                disabled={deletingId === s.id}
                                className="btn-danger text-xs px-3"
                              >
                                {deletingId === s.id ? "Deleting..." : "Confirm Delete"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(null)}
                                disabled={deletingId === s.id}
                                className="btn-secondary text-xs px-2.5"
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(s.id)}
                              disabled={isActive}
                              title={
                                isActive
                                  ? "Stop the active session before deleting it"
                                  : "Delete recorded session"
                              }
                              className="btn-danger text-xs px-3"
                            >
                              Delete
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  );
}
