export type VehicleCategory = "car" | "motorcycle" | "bus" | "truck";
export type TrafficCondition = "Low / Smooth" | "Medium / Moderate" | "High / Congested";
export type WorkerStatus = "idle" | "starting" | "running" | "stopped" | "completed" | "error";
export type ModelPreset = "yolov8n" | "yolov8s";

export interface DetectionConfig {
  model_name: ModelPreset;
  conf_threshold: number;
  imgsz: 320 | 480 | 640 | 960;
  frame_stride: number;
  prefer_directml: boolean;
  prefer_mps: boolean;
}

export interface CountingLineConfig {
  line_id: string;
  p1: [number, number];
  p2: [number, number];
  invert_direction: boolean;
}

export interface ROIConfig {
  polygon: [number, number][];
  capacity_vehicles: number;
  saturation_occupancy: number;
}

export interface DensityAndClassificationConfig {
  ema_alpha: number;
  rolling_window_seconds: number;
  occupancy_weight: number;
  count_weight: number;
  medium_threshold: number;
  high_threshold: number;
  hysteresis: number;
  enable_speed_congestion_boost: boolean;
  stationary_speed_norm_per_sec: number;
  min_vehicles_for_speed_boost: number;
  max_speed_congestion_boost: number;
}

export interface PipelineConfig {
  detection: DetectionConfig;
  counting_line: CountingLineConfig;
  roi: ROIConfig;
  analysis: DensityAndClassificationConfig;
  max_trajectory_length: number;
}

export interface VideoMetadata {
  source_label: string;
  is_live_camera: boolean;
  is_network_stream?: boolean;
  width: number;
  height: number;
  fps: number;
  total_frames: number | null;
}

export interface CountingSnapshot {
  total_counted: number;
  incoming_count: number;
  outgoing_count: number;
  by_category: Record<VehicleCategory, number>;
  incoming_by_category: Record<VehicleCategory, number>;
  outgoing_by_category: Record<VehicleCategory, number>;
}

export interface TrafficDensitySnapshot {
  vehicles_in_roi: number;
  roi_occupancy_ratio: number;
  raw_density_score: number;
  smoothed_density_score: number;
  rolling_density_score: number;
  avg_roi_speed_norm_per_sec: number | null;
  traffic_condition: TrafficCondition;
}

export interface LiveTelemetry {
  frame_index: number;
  timestamp_sec: number;
  frame_width: number;
  frame_height: number;
  inference_ran: boolean;
  inference_latency_ms: number;
  inference_fps: number;
  active_provider: string;
  model_name: string;
  current_detected_count: number;
  current_by_category: Record<VehicleCategory, number>;
  counts: CountingSnapshot;
  traffic: TrafficDensitySnapshot;
}

export interface CurrentSessionStatus {
  session_id: number | null;
  session_name: string | null;
  source_type: string | null;
  source_label: string | null;
  loop_file: boolean;
  status: WorkerStatus;
  error_message: string | null;
  frame_seq: number;
  video_metadata: VideoMetadata | null;
  telemetry: LiveTelemetry | null;
  config: PipelineConfig;
}

export interface StartSessionPayload {
  source: string;
  source_type?: "auto" | "sample" | "upload" | "file" | "webcam" | "cctv";
  name?: string;
  loop_file?: boolean;
  realtime_pace?: boolean;
}

export interface VideoSourceItem {
  id: string;
  label: string;
  source_type: "sample" | "upload" | "webcam" | "cctv";
  source: string;
  size_bytes: number | null;
  masked_url?: string | null;
}

export interface CctvProbeResponse {
  reachable: boolean;
  masked_url: string;
  metadata: VideoMetadata;
}

export interface PantauSemarCamera {
  id: string;
  title: string;
  category_key: string;
  category_label: string;
  status: string;
  stream_url: string;
}

export interface PantauSemarCatalog {
  category_key: string;
  category_label: string;
  page: number;
  total_pages: number;
  total_streams: number;
  categories: { key: string; label: string }[];
  cameras: PantauSemarCamera[];
}

export interface UploadVideoResponse {
  filename: string;
  source: string;
  source_type: "upload";
  size_bytes: number;
  metadata: VideoMetadata;
}

export interface SessionSummary {
  id: number;
  name: string;
  source_type: string;
  source_label: string;
  model_name: string;
  status: string;
  error_message: string | null;
  started_at: string;
  ended_at: string | null;
  total_counted: number;
  incoming_count: number;
  outgoing_count: number;
  car_count: number;
  motorcycle_count: number;
  bus_count: number;
  truck_count: number;
  avg_density_score: number;
  peak_density_score: number;
  dominant_condition: string;
}

export interface SnapshotRecord {
  id: number;
  session_id: number;
  recorded_at: string;
  video_timestamp_sec: number;
  frame_index: number;
  current_detected_count: number;
  vehicles_in_roi: number;
  roi_occupancy_ratio: number;
  raw_density_score: number;
  smoothed_density_score: number;
  rolling_density_score: number;
  traffic_condition: string;
  inference_fps: number;
  total_counted: number;
  incoming_count: number;
  outgoing_count: number;
  interval_total_counted: number;
  interval_incoming_count: number;
  interval_outgoing_count: number;
  car_count: number;
  motorcycle_count: number;
  bus_count: number;
  truck_count: number;
}

export interface ConditionDistributionItem {
  condition: string;
  count: number;
  percentage: number;
}

export interface AnalyticsSummary {
  total_sessions: number;
  total_snapshots: number;
  total_counted: number;
  incoming_count: number;
  outgoing_count: number;
  by_category: Record<VehicleCategory, number>;
  avg_density_score: number;
  peak_density_score: number;
  avg_occupancy_ratio: number;
  condition_distribution: ConditionDistributionItem[];
  timeline: SnapshotRecord[];
}
