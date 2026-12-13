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

  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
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
      setLoading(false);
    }
  }, [selectedSessionId, startDate, endDate]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  const handleDeleteSession = async (sessionId: number) => {
    setDeletingId(sessionId);
    setError(null);
    try {
      await api.deleteAnalyticsSession(sessionId);
      if (selectedSessionId === String(sessionId)) {
        setSelectedSessionId("");
      }
      await loadAnalytics();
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
          <h1 className="text-xl sm:text-2xl font-semibold m-0">Historical Traffic Analytics</h1>
          <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
            Inspect persisted SQLite monitoring sessions, density timelines, and export filtered CSV records.
          </p>
        </div>

        <a
          href={csvUrl}
          download
          className="btn-primary self-start sm:self-auto no-underline"
        >
          <DownloadIcon />
          <span>Export CSV</span>
        </a>
      </div>

      {/* Filter bar */}
      <section aria-label="Historical analytics filters" className="panel-surface p-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[minmax(200px,1.4fr)_1fr_1fr_auto] gap-3 items-end">
          <div>
            <label htmlFor="analytics-session-select" className="block text-xs font-medium mb-1.5">
              Monitoring Session
            </label>
            <select
              id="analytics-session-select"
              className="control-input"
              value={selectedSessionId}
              onChange={(e) => setSelectedSessionId(e.target.value)}
            >
              <option value="">All recorded sessions</option>
              {sessions.map((s) => (
                <option key={s.id} value={String(s.id)}>
                  #{s.id} {s.name} ({s.total_counted} veh)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="analytics-start-date" className="block text-xs font-medium mb-1.5">
              Start Date (UTC)
            </label>
            <input
              id="analytics-start-date"
              type="date"
              className="control-input"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <div>
            <label htmlFor="analytics-end-date" className="block text-xs font-medium mb-1.5">
              End Date (UTC)
            </label>
            <input
              id="analytics-end-date"
              type="date"
              className="control-input"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>

          <div className="flex items-center gap-2">
            <button type="button" onClick={() => void loadAnalytics()} className="btn-secondary flex-1 sm:flex-none">
              Refresh
            </button>
            {selectedSessionId || startDate || endDate ? (
              <button type="button" onClick={handleClearFilters} className="btn-secondary flex-1 sm:flex-none">
                Clear
              </button>
            ) : null}
          </div>
        </div>
      </section>

      {error ? (
        <StateBanner
          variant="error"
          title="Could not load analytics data"
          description={error}
          action={
            <button type="button" onClick={() => void loadAnalytics()} className="btn-primary">
              Retry
            </button>
          }
        />
      ) : null}

      {loading ? (
        <StateBanner
          variant="loading"
          title="Loading historical analytics"
          description="Querying persisted monitoring sessions and time-series snapshots from SQLite."
        />
      ) : !summary || summary.total_snapshots === 0 ? (
        <StateBanner
          variant="empty"
          title="No historical traffic snapshots found"
          description={
            selectedSessionId || startDate || endDate
              ? "No snapshots match the selected session or date filter. Clear filters or pick another session."
              : "No sessions have flushed statistics to SQLite yet. Start monitoring on Live Monitor to record traffic data."
          }
          action={
            selectedSessionId || startDate || endDate ? (
              <button type="button" onClick={handleClearFilters} className="btn-primary">
                Clear Filters
              </button>
            ) : (
              <button type="button" onClick={onGoToLive} className="btn-primary">
                Open Live Monitor
              </button>
            )
          }
        />
      ) : (
        <>
          {/* Summary strip: asymmetric emphasis on counted volume + density */}
          <section aria-label="Aggregated period metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="panel-surface p-4">
              <p className="text-xs m-0" style={{ color: "var(--text-secondary)" }}>
                Total vehicles counted
              </p>
              <p className="text-2xl font-semibold font-mono-num m-0 mt-1">
                {summary.total_counted}
              </p>
              <p className="text-xs m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                In {summary.incoming_count} / Out {summary.outgoing_count}
              </p>
            </div>

            <div className="panel-surface p-4">
              <p className="text-xs m-0" style={{ color: "var(--text-secondary)" }}>
                Average / peak density
              </p>
              <p className="text-2xl font-semibold font-mono-num m-0 mt-1">
                {summary.avg_density_score.toFixed(1)}
                <span className="text-sm font-normal ml-1.5" style={{ color: "var(--text-secondary)" }}>
                  / peak {summary.peak_density_score.toFixed(1)}
                </span>
              </p>
              <p className="text-xs m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                Avg ROI occupancy {(summary.avg_occupancy_ratio * 100).toFixed(1)}%
              </p>
            </div>

            <div className="panel-surface p-4">
              <p className="text-xs m-0" style={{ color: "var(--text-secondary)" }}>
                Recorded coverage
              </p>
              <p className="text-2xl font-semibold font-mono-num m-0 mt-1">
                {summary.total_sessions}
                <span className="text-sm font-normal ml-1.5" style={{ color: "var(--text-secondary)" }}>
                  {summary.total_sessions === 1 ? "session" : "sessions"}
                </span>
              </p>
              <p className="text-xs m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                {summary.total_snapshots} periodic snapshots
              </p>
            </div>

            <div className="panel-surface p-4">
              <p className="text-xs m-0" style={{ color: "var(--text-secondary)" }}>
                Dominant vehicle class
              </p>
              {(() => {
                const top = [...categoryChartData].sort((a, b) => b.count - a.count)[0];
                return (
                  <>
                    <p className="text-2xl font-semibold m-0 mt-1">
                      {top && top.count > 0 ? top.category : "None"}
                    </p>
                    <p className="text-xs m-0 mt-1 font-mono-num" style={{ color: "var(--text-secondary)" }}>
                      {top ? `${top.count} counted` : "0 counted"}
                    </p>
                  </>
                );
              })()}
            </div>
          </section>

          {/* Primary timeline charts */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <section className="panel-surface p-4">
              <h2 className="text-sm font-semibold m-0">
                How many vehicles crossed the virtual line over time?
              </h2>
              <p className="text-xs m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Incoming and outgoing crossings per flush interval
              </p>
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={timelineData} margin={{ top: 8, right: 12, left: -10, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="timeLabel" tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-panel)",
                        border: "1px solid var(--border-control)",
                        color: "var(--text-primary)",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Bar dataKey="interval_incoming_count" name="Incoming" stackId="dir" fill="var(--chart-in)" />
                    <Bar dataKey="interval_outgoing_count" name="Outgoing" stackId="dir" fill="var(--chart-out)" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="panel-surface p-4">
              <h2 className="text-sm font-semibold m-0">
                How did traffic density trend against condition thresholds?
              </h2>
              <p className="text-xs m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Rolling window score (solid) vs EMA smoothed score (dashed), thresholds at {medThresh} and {highThresh}
              </p>
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={timelineData} margin={{ top: 8, right: 12, left: -10, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="timeLabel" tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-panel)",
                        border: "1px solid var(--border-control)",
                        color: "var(--text-primary)",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <ReferenceLine y={medThresh} stroke="var(--state-moderate-bar)" strokeDasharray="4 4" />
                    <ReferenceLine y={highThresh} stroke="var(--state-congested-bar)" strokeDasharray="4 4" />
                    <Line
                      type="monotone"
                      dataKey="rolling_density_score"
                      name="Rolling density"
                      stroke="var(--chart-density)"
                      strokeWidth={2}
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="smoothed_density_score"
                      name="EMA density"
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
            <section className="panel-surface p-4">
              <h2 className="text-sm font-semibold m-0">
                What share of snapshots fell into each traffic condition?
              </h2>
              <p className="text-xs m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Distribution across all {summary.total_snapshots} recorded intervals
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
                        <span className="font-medium" style={{ color: textColor }}>
                          {item.condition}
                        </span>
                        <span className="font-mono-num text-xs" style={{ color: "var(--text-secondary)" }}>
                          {item.count} snapshots ({item.percentage.toFixed(1)}%)
                        </span>
                      </div>
                      <div
                        className="h-3 w-full rounded-[2px] overflow-hidden"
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

            <section className="panel-surface p-4">
              <h2 className="text-sm font-semibold m-0">
                Which vehicle categories made up the counted flow?
              </h2>
              <p className="text-xs m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
                Cumulative crossings per COCO vehicle class
              </p>
              <div className="w-full h-[220px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={categoryChartData} margin={{ top: 8, right: 12, left: -10, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="category" tick={{ fill: "var(--chart-axis)", fontSize: 12 }} />
                    <YAxis allowDecimals={false} tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-panel)",
                        border: "1px solid var(--border-control)",
                        color: "var(--text-primary)",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" name="Counted" fill="var(--chart-out)" radius={[2, 2, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>
        </>
      )}

      {/* Recorded sessions table */}
      {sessions.length > 0 ? (
        <section className="panel-surface p-4">
          <div className="flex items-baseline justify-between gap-2 mb-3">
            <h2 className="text-sm font-semibold m-0">Recorded Monitoring Sessions</h2>
            <span className="text-xs font-mono-num" style={{ color: "var(--text-secondary)" }}>
              {sessions.length} shown
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm border-collapse min-w-[720px]">
              <thead>
                <tr
                  className="text-left text-xs border-b"
                  style={{ color: "var(--text-secondary)", borderColor: "var(--border-subtle)" }}
                >
                  <th className="py-2 pr-3 font-medium">Session</th>
                  <th className="py-2 pr-3 font-medium">Source &amp; Model</th>
                  <th className="py-2 pr-3 font-medium text-right">Counted (In/Out)</th>
                  <th className="py-2 pr-3 font-medium text-right">Avg / Peak Density</th>
                  <th className="py-2 pr-3 font-medium">Condition</th>
                  <th className="py-2 pr-3 font-medium">Started</th>
                  <th className="py-2 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {sessions.map((s) => {
                  const isActive = s.id === activeSessionId;
                  const isFiltered = selectedSessionId === String(s.id);
                  return (
                    <tr
                      key={s.id}
                      className="border-b last:border-b-0"
                      style={{ borderColor: "var(--border-subtle)" }}
                    >
                      <td className="py-2.5 pr-3">
                        <div className="font-medium">
                          #{s.id} {s.name}
                        </div>
                        <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
                          Status: {s.status}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono-num text-xs">
                        <div>{s.source_label}</div>
                        <div style={{ color: "var(--text-secondary)" }}>{s.model_name}</div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono-num">
                        <span className="font-semibold">{s.total_counted}</span>
                        <span className="text-xs ml-1.5" style={{ color: "var(--text-secondary)" }}>
                          ({s.incoming_count}/{s.outgoing_count})
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono-num">
                        {s.avg_density_score.toFixed(1)} / {s.peak_density_score.toFixed(1)}
                      </td>
                      <td className="py-2.5 pr-3 text-xs font-medium">{s.dominant_condition}</td>
                      <td className="py-2.5 pr-3 text-xs font-mono-num" style={{ color: "var(--text-secondary)" }}>
                        {formatSessionDate(s.started_at)}
                      </td>
                      <td className="py-2.5 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedSessionId(isFiltered ? "" : String(s.id))}
                            className="btn-secondary text-xs px-2.5"
                          >
                            {isFiltered ? "Show All" : "Filter"}
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDeleteSession(s.id)}
                            disabled={isActive || deletingId === s.id}
                            title={isActive ? "Stop the active session before deleting it" : "Delete session"}
                            className="btn-danger text-xs px-2.5"
                          >
                            {deletingId === s.id ? "Deleting..." : "Delete"}
                          </button>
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
