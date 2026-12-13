import type { CurrentSessionStatus, TrafficCondition, VehicleCategory } from "../types/traffic";

interface LiveTelemetryPanelProps {
  liveState: CurrentSessionStatus | null;
}

const CATEGORIES: { key: VehicleCategory; label: string; swatch: string }[] = [
  { key: "car", label: "Car", swatch: "#1EAAEB" },
  { key: "motorcycle", label: "Motorcycle", swatch: "#F5BE1E" },
  { key: "bus", label: "Bus", swatch: "#3CC85A" },
  { key: "truck", label: "Truck", swatch: "#F06E3C" },
];

function conditionTokens(condition: TrafficCondition | undefined) {
  if (condition === "High / Congested") {
    return {
      text: "var(--state-congested-text)",
      bg: "var(--state-congested-bg)",
      bar: "var(--state-congested-bar)",
      summary: "Heavy vehicle occupancy inside the monitored road zone.",
    };
  }
  if (condition === "Medium / Moderate") {
    return {
      text: "var(--state-moderate-text)",
      bg: "var(--state-moderate-bg)",
      bar: "var(--state-moderate-bar)",
      summary: "Moderate vehicle buildup inside the monitored road zone.",
    };
  }
  return {
    text: "var(--state-smooth-text)",
    bg: "var(--state-smooth-bg)",
    bar: "var(--state-smooth-bar)",
    summary: "Traffic is moving smoothly with low road zone occupancy.",
  };
}

export function LiveTelemetryPanel({ liveState }: LiveTelemetryPanelProps) {
  const telemetry = liveState?.telemetry ?? null;
  const config = liveState?.config;
  const condition = telemetry?.traffic.traffic_condition;
  const tokens = conditionTokens(condition);

  const densityScore = telemetry?.traffic.rolling_density_score ?? 0;
  const occupancyPct = telemetry ? telemetry.traffic.roi_occupancy_ratio * 100 : 0;
  const medThresh = config?.analysis.medium_threshold ?? 35;
  const highThresh = config?.analysis.high_threshold ?? 65;

  const totalCounted = telemetry?.counts.total_counted ?? 0;
  const incomingCount = telemetry?.counts.incoming_count ?? 0;
  const outgoingCount = telemetry?.counts.outgoing_count ?? 0;
  const incomingPct = totalCounted > 0 ? Math.round((incomingCount / totalCounted) * 100) : 0;
  const outgoingPct = totalCounted > 0 ? 100 - incomingPct : 0;

  return (
    <aside
      aria-label="Real-time traffic statistics"
      className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-1 gap-5"
    >
      {/* 1. Primary Traffic Condition & Density Card */}
      <section
        className="panel-surface p-5"
        style={{
          borderLeft: `4px solid ${telemetry ? tokens.bar : "var(--border-control)"}`,
        }}
      >
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-sm font-medium m-0" style={{ color: "var(--text-secondary)" }}>
              Traffic Condition
            </p>
            <p
              className="text-2xl font-bold mt-1 m-0"
              style={{ color: telemetry ? tokens.text : "var(--text-primary)" }}
            >
              {telemetry ? telemetry.traffic.traffic_condition : "Standby"}
            </p>
            <p className="text-sm mt-1 m-0 leading-snug" style={{ color: "var(--text-secondary)" }}>
              {telemetry ? tokens.summary : "Start a video stream to measure real-time road density."}
            </p>
          </div>

          <div className="text-right shrink-0">
            <p className="text-sm font-medium m-0" style={{ color: "var(--text-secondary)" }}>
              Density Score
            </p>
            <p className="text-3xl font-bold font-mono-num m-0 mt-1">
              {telemetry ? densityScore.toFixed(1) : "--"}
              <span className="text-sm font-normal ml-1" style={{ color: "var(--text-secondary)" }}>
                / 100
              </span>
            </p>
          </div>
        </div>

        {/* Visual 3-tier density scale */}
        <div className="mt-4">
          <div
            className="relative h-3.5 w-full rounded-[3px] overflow-hidden"
            style={{ backgroundColor: "var(--bg-elevated)" }}
            aria-label={`Traffic density score ${densityScore.toFixed(1)} out of 100`}
          >
            <div
              className="h-full transition-all"
              style={{
                width: `${Math.min(100, Math.max(0, densityScore))}%`,
                backgroundColor: telemetry ? tokens.bar : "var(--border-control)",
              }}
            />
            <div
              aria-hidden="true"
              className="absolute top-0 bottom-0 w-0.5"
              style={{ left: `${medThresh}%`, backgroundColor: "var(--text-primary)" }}
            />
            <div
              aria-hidden="true"
              className="absolute top-0 bottom-0 w-0.5"
              style={{ left: `${highThresh}%`, backgroundColor: "var(--text-primary)" }}
            />
          </div>
          <div
            className="flex items-center justify-between text-xs sm:text-sm mt-1.5 font-mono-num"
            style={{ color: "var(--text-secondary)" }}
          >
            <span>0 Smooth</span>
            <span>{medThresh} Moderate</span>
            <span>{highThresh} Congested</span>
          </div>
        </div>

        {/* 3 Clear Live ROI Counters */}
        <dl
          className="grid grid-cols-3 gap-3 mt-4 pt-4 border-t m-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div>
            <dt className="text-sm" style={{ color: "var(--text-secondary)" }}>
              In Frame
            </dt>
            <dd className="text-2xl font-bold font-mono-num m-0 mt-0.5">
              {telemetry ? telemetry.current_detected_count : "--"}
            </dd>
          </div>
          <div>
            <dt className="text-sm" style={{ color: "var(--text-secondary)" }}>
              Inside ROI
            </dt>
            <dd className="text-2xl font-bold font-mono-num m-0 mt-0.5">
              {telemetry ? telemetry.traffic.vehicles_in_roi : "--"}
            </dd>
          </div>
          <div>
            <dt className="text-sm" style={{ color: "var(--text-secondary)" }}>
              Area Filled
            </dt>
            <dd className="text-2xl font-bold font-mono-num m-0 mt-0.5">
              {telemetry ? `${occupancyPct.toFixed(1)}%` : "--"}
            </dd>
          </div>
        </dl>

        <p className="text-xs mt-3 mb-0" style={{ color: "var(--text-secondary)" }}>
          Note: Video-analytics estimate based on ROI area occupancy and vehicle count, not official highway LOS.
        </p>
      </section>

      {/* 2. Directional Vehicle Counts & Category Breakdown */}
      <section className="panel-surface p-5 flex flex-col gap-4">
        <div className="flex items-baseline justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold m-0">Total Vehicles Counted</h3>
            <p className="text-sm m-0 mt-0.5" style={{ color: "var(--text-secondary)" }}>
              Vehicles crossing the virtual counting line this session
            </p>
          </div>
          <p className="text-3xl font-bold font-mono-num m-0">
            {telemetry ? totalCounted : "--"}
          </p>
        </div>

        {/* Readable Incoming vs Outgoing side-by-side summary */}
        <div
          className="grid grid-cols-2 gap-3 pt-3 border-t"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div>
            <span className="text-sm font-medium block" style={{ color: "var(--chart-in)" }}>
              Incoming (IN)
            </span>
            <span className="text-2xl font-bold font-mono-num">
              {telemetry ? incomingCount : "--"}
            </span>
            <span className="text-sm font-mono-num ml-1.5" style={{ color: "var(--text-secondary)" }}>
              {telemetry ? `(${incomingPct}%)` : ""}
            </span>
          </div>
          <div className="text-right">
            <span className="text-sm font-medium block" style={{ color: "var(--chart-out)" }}>
              Outgoing (OUT)
            </span>
            <span className="text-2xl font-bold font-mono-num">
              {telemetry ? outgoingCount : "--"}
            </span>
            <span className="text-sm font-mono-num ml-1.5" style={{ color: "var(--text-secondary)" }}>
              {telemetry ? `(${outgoingPct}%)` : ""}
            </span>
          </div>
        </div>

        <div
          className="h-3 w-full rounded-[3px] overflow-hidden flex"
          style={{ backgroundColor: "var(--bg-elevated)" }}
        >
          <div style={{ width: `${incomingPct}%`, backgroundColor: "var(--chart-in)" }} />
          <div style={{ width: `${outgoingPct}%`, backgroundColor: "var(--chart-out)" }} />
        </div>

        {/* Category breakdown rows with matching box color swatches */}
        <div className="pt-2">
          <div
            className="grid grid-cols-[1fr_76px_84px] text-sm font-medium pb-2 border-b"
            style={{ color: "var(--text-secondary)", borderColor: "var(--border-subtle)" }}
          >
            <span>Vehicle Type</span>
            <span className="text-right">Now</span>
            <span className="text-right">Counted</span>
          </div>
          <div className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
            {CATEGORIES.map(({ key, label, swatch }) => {
              const counted = telemetry ? telemetry.counts.by_category[key] : 0;
              const share = totalCounted > 0 ? Math.round((counted / totalCounted) * 100) : 0;
              return (
                <div
                  key={key}
                  className="py-2.5 grid grid-cols-[1fr_76px_84px] items-center gap-2 text-sm"
                  style={{ borderColor: "var(--border-subtle)" }}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 font-medium">
                      <span
                        aria-hidden="true"
                        className="w-3 h-3 rounded-[2px] shrink-0"
                        style={{ backgroundColor: swatch }}
                      />
                      <span>{label}</span>
                    </div>
                    {telemetry && totalCounted > 0 ? (
                      <div
                        className="h-1.5 w-full max-w-[140px] rounded-[2px] overflow-hidden mt-1.5"
                        style={{ backgroundColor: "var(--bg-elevated)" }}
                      >
                        <div
                          className="h-full"
                          style={{ width: `${share}%`, backgroundColor: swatch }}
                        />
                      </div>
                    ) : null}
                  </div>
                  <span className="text-right font-mono-num text-base">
                    {telemetry ? telemetry.current_by_category[key] : "--"}
                  </span>
                  <span className="text-right font-mono-num text-base font-bold">
                    {telemetry ? counted : "--"}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Engine performance strip */}
        <dl
          className="grid grid-cols-2 gap-x-4 gap-y-2.5 pt-3 border-t text-sm m-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Processing Speed</dt>
            <dd className="font-mono-num font-semibold m-0 mt-0.5">
              {telemetry ? `${telemetry.inference_fps.toFixed(1)} FPS` : "--"}
            </dd>
          </div>
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Inference Time</dt>
            <dd className="font-mono-num font-semibold m-0 mt-0.5">
              {telemetry ? `${telemetry.inference_latency_ms.toFixed(1)} ms` : "--"}
            </dd>
          </div>
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Detection Model</dt>
            <dd className="font-mono-num m-0 mt-0.5">
              {telemetry ? telemetry.model_name : config?.detection.model_name ?? "--"}
            </dd>
          </div>
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Hardware</dt>
            <dd className="font-mono-num m-0 mt-0.5">
              {telemetry ? telemetry.active_provider : "--"}
            </dd>
          </div>
        </dl>
      </section>
    </aside>
  );
}
