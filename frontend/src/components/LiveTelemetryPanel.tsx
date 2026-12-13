import type { CurrentSessionStatus, TrafficCondition, VehicleCategory } from "../types/traffic";

interface LiveTelemetryPanelProps {
  liveState: CurrentSessionStatus | null;
}

const CATEGORIES: { key: VehicleCategory; label: string }[] = [
  { key: "car", label: "Car" },
  { key: "motorcycle", label: "Motorcycle" },
  { key: "bus", label: "Bus" },
  { key: "truck", label: "Truck" },
];

function conditionTokens(condition: TrafficCondition | undefined) {
  if (condition === "High / Congested") {
    return {
      text: "var(--state-congested-text)",
      bg: "var(--state-congested-bg)",
      bar: "var(--state-congested-bar)",
    };
  }
  if (condition === "Medium / Moderate") {
    return {
      text: "var(--state-moderate-text)",
      bg: "var(--state-moderate-bg)",
      bar: "var(--state-moderate-bar)",
    };
  }
  return {
    text: "var(--state-smooth-text)",
    bg: "var(--state-smooth-bg)",
    bar: "var(--state-smooth-bar)",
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
    <aside aria-label="Real-time traffic telemetry" className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-1 gap-4">
      {/* Primary decision block: current traffic condition and density */}
      <section
        className="panel-surface p-4"
        style={{
          borderLeft: `3px solid ${telemetry ? tokens.bar : "var(--border-control)"}`,
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-medium m-0" style={{ color: "var(--text-secondary)" }}>
              Current traffic condition
            </p>
            <p
              className="text-xl font-semibold mt-1 m-0"
              style={{ color: telemetry ? tokens.text : "var(--text-primary)" }}
            >
              {telemetry ? telemetry.traffic.traffic_condition : "Waiting for stream"}
            </p>
          </div>
          <div className="text-right">
            <p className="text-xs m-0" style={{ color: "var(--text-secondary)" }}>
              Density score
            </p>
            <p className="text-2xl font-semibold font-mono-num m-0 mt-0.5">
              {telemetry ? densityScore.toFixed(1) : "--"}
              <span className="text-xs font-normal ml-1" style={{ color: "var(--text-secondary)" }}>
                / 100
              </span>
            </p>
          </div>
        </div>

        <div className="mt-3">
          <div
            className="relative h-2.5 w-full rounded-[2px] overflow-hidden"
            style={{ backgroundColor: "var(--bg-elevated)" }}
            aria-label={`Traffic density score ${densityScore.toFixed(1)} out of 100`}
          >
            <div
              className="h-full"
              style={{
                width: `${Math.min(100, Math.max(0, densityScore))}%`,
                backgroundColor: telemetry ? tokens.bar : "var(--border-control)",
              }}
            />
            <div
              aria-hidden="true"
              className="absolute top-0 bottom-0 w-px"
              style={{ left: `${medThresh}%`, backgroundColor: "var(--text-primary)" }}
            />
            <div
              aria-hidden="true"
              className="absolute top-0 bottom-0 w-px"
              style={{ left: `${highThresh}%`, backgroundColor: "var(--text-primary)" }}
            />
          </div>
          <div
            className="flex items-center justify-between text-xs mt-1.5 font-mono-num"
            style={{ color: "var(--text-secondary)" }}
          >
            <span>0</span>
            <span>Mod {medThresh}</span>
            <span>High {highThresh}</span>
            <span>100</span>
          </div>
        </div>

        <dl className="grid grid-cols-3 gap-2 mt-4 pt-3 border-t m-0" style={{ borderColor: "var(--border-subtle)" }}>
          <div>
            <dt className="text-xs" style={{ color: "var(--text-secondary)" }}>
              Detected
            </dt>
            <dd className="text-lg font-semibold font-mono-num m-0 mt-0.5">
              {telemetry ? telemetry.current_detected_count : "--"}
            </dd>
          </div>
          <div>
            <dt className="text-xs" style={{ color: "var(--text-secondary)" }}>
              In ROI
            </dt>
            <dd className="text-lg font-semibold font-mono-num m-0 mt-0.5">
              {telemetry ? telemetry.traffic.vehicles_in_roi : "--"}
            </dd>
          </div>
          <div>
            <dt className="text-xs" style={{ color: "var(--text-secondary)" }}>
              ROI Occupancy
            </dt>
            <dd className="text-lg font-semibold font-mono-num m-0 mt-0.5">
              {telemetry ? `${occupancyPct.toFixed(1)}%` : "--"}
            </dd>
          </div>
        </dl>

        <p className="text-xs mt-3 mb-0" style={{ color: "var(--text-secondary)" }}>
          Estimated from ROI occupancy and smoothed vehicle count, not calibrated highway LOS.
        </p>
      </section>

      {/* Directional crossings & category breakdown */}
      <section className="panel-surface p-4 flex flex-col gap-4">
        <div className="flex items-baseline justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold m-0">Session vehicle counts</h3>
            <p className="text-xs m-0 mt-0.5" style={{ color: "var(--text-secondary)" }}>
              Virtual line crossings by direction and class
            </p>
          </div>
          <p className="text-2xl font-semibold font-mono-num m-0">
            {telemetry ? totalCounted : "--"}
          </p>
        </div>

        <div>
          <div className="flex items-center justify-between text-xs mb-1.5 font-mono-num">
            <span style={{ color: "var(--chart-in)" }}>
              Incoming: {telemetry ? incomingCount : "--"} ({incomingPct}%)
            </span>
            <span style={{ color: "var(--chart-out)" }}>
              Outgoing: {telemetry ? outgoingCount : "--"} ({outgoingPct}%)
            </span>
          </div>
          <div
            className="h-2.5 w-full rounded-[2px] overflow-hidden flex"
            style={{ backgroundColor: "var(--bg-elevated)" }}
          >
            <div style={{ width: `${incomingPct}%`, backgroundColor: "var(--chart-in)" }} />
            <div style={{ width: `${outgoingPct}%`, backgroundColor: "var(--chart-out)" }} />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr
                className="text-left text-xs border-b"
                style={{ color: "var(--text-secondary)", borderColor: "var(--border-subtle)" }}
              >
                <th className="py-1.5 font-medium">Category</th>
                <th className="py-1.5 font-medium text-right">In Frame</th>
                <th className="py-1.5 font-medium text-right">Counted</th>
              </tr>
            </thead>
            <tbody>
              {CATEGORIES.map(({ key, label }) => (
                <tr
                  key={key}
                  className="border-b last:border-b-0"
                  style={{ borderColor: "var(--border-subtle)" }}
                >
                  <td className="py-2 font-medium">{label}</td>
                  <td className="py-2 text-right font-mono-num">
                    {telemetry ? telemetry.current_by_category[key] : "--"}
                  </td>
                  <td className="py-2 text-right font-mono-num font-semibold">
                    {telemetry ? telemetry.counts.by_category[key] : "--"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <dl
          className="grid grid-cols-2 gap-x-4 gap-y-2 pt-3 border-t text-xs m-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Inference FPS</dt>
            <dd className="font-mono-num text-sm font-semibold m-0 mt-0.5">
              {telemetry ? `${telemetry.inference_fps.toFixed(1)} FPS` : "--"}
            </dd>
          </div>
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Latency</dt>
            <dd className="font-mono-num text-sm font-semibold m-0 mt-0.5">
              {telemetry ? `${telemetry.inference_latency_ms.toFixed(1)} ms` : "--"}
            </dd>
          </div>
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Detector</dt>
            <dd className="font-mono-num text-sm m-0 mt-0.5">
              {telemetry ? telemetry.model_name : config?.detection.model_name ?? "--"}
            </dd>
          </div>
          <div>
            <dt style={{ color: "var(--text-secondary)" }}>Accelerator</dt>
            <dd className="font-mono-num text-sm m-0 mt-0.5">
              {telemetry ? telemetry.active_provider : "--"}
            </dd>
          </div>
        </dl>
      </section>
    </aside>
  );
}
