/**
 * Types mirroring contracts/openapi.yaml and contracts/taxonomy.json (v1.0.0).
 * Do NOT add undocumented API fields here; submit a Change Request instead.
 */

export const WASTE_CLASSES = [
  'plastic_bottle',
  'cardboard',
  'plastic_bag',
  'other_litter',
] as const;
export type WasteClass = (typeof WASTE_CLASSES)[number];

export const DETECTION_MODES = ['mock', 'real'] as const;
export type DetectionMode = (typeof DETECTION_MODES)[number];

export const JOB_STATUSES = ['QUEUED', 'PROCESSING', 'COMPLETED', 'FAILED'] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

export const TASK_STATUSES = ['OPEN', 'IN_PROGRESS', 'RESOLVED', 'DISMISSED'] as const;
export type TaskStatus = (typeof TASK_STATUSES)[number];

export const GPS_MATCH_STATUSES = ['exact', 'interpolated', 'unmatched'] as const;
export type GpsMatchStatus = (typeof GPS_MATCH_STATUSES)[number];

export const TIMESTAMP_SOURCES = ['pts', 'fps_fallback'] as const;
export type TimestampSource = (typeof TIMESTAMP_SOURCES)[number];

export type GpsSource = 'synthetic_csv';

export const ERROR_CODES = [
  'INVALID_FILE_TYPE',
  'INVALID_GPS_CSV',
  'INVALID_PATH',
  'RESOURCE_NOT_FOUND',
  'INVALID_JOB_STATE',
  'INVALID_TASK_TRANSITION',
  'FILE_TOO_LARGE',
  'MISSING_VIDEO_START_TIME',
  'GPS_TIMELINE_MISMATCH',
  'PROCESS_RESTARTED',
  'INTERNAL_ERROR',
] as const;
export type ErrorCode = (typeof ERROR_CODES)[number];

export const JOB_TRANSITIONS: Readonly<Record<JobStatus, readonly JobStatus[]>> = {
  QUEUED: ['PROCESSING', 'FAILED'],
  PROCESSING: ['COMPLETED', 'FAILED'],
  COMPLETED: [],
  FAILED: ['QUEUED'],
};

export const TASK_TRANSITIONS: Readonly<Record<TaskStatus, readonly TaskStatus[]>> = {
  OPEN: ['IN_PROGRESS', 'RESOLVED', 'DISMISSED'],
  IN_PROGRESS: ['RESOLVED', 'DISMISSED', 'OPEN'],
  RESOLVED: ['OPEN'],
  DISMISSED: ['OPEN'],
};

export const ACTIVE_TASK_STATUSES_FOR_DEDUP: readonly TaskStatus[] = ['OPEN', 'IN_PROGRESS'];

export interface BoundingBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface ErrorDetail {
  code: ErrorCode;
  message: string;
  details: Record<string, unknown>;
  request_id: string;
}

export interface ErrorResponse {
  error: ErrorDetail;
}

export interface HealthResponse {
  status: 'ok';
  database: 'sqlite';
  storage_ready: boolean;
}

export interface ListResponse<T> {
  items: T[];
}

export interface VideoUploadResponse {
  video_id: string;
  job_id: string;
  status: 'QUEUED';
  detection_mode: DetectionMode;
  is_mock: boolean;
  gps_source: GpsSource;
  is_synthetic_gps: true;
  gps_time_offset_sec: number;
  video_start_utc: string;
}

export interface VideoSummary {
  id: string;
  original_filename: string;
  duration_sec: number | null;
  video_start_utc: string;
  gps_source: GpsSource;
  is_synthetic_gps: true;
  gps_point_count: number;
  created_at: string;
}

export interface JobSummary {
  id: string;
  video_id: string;
  status: JobStatus;
  detection_mode: DetectionMode;
  is_mock: boolean;
  model_name: string | null;
  model_version: string | null;
  attempt_count: number;
  frames_sampled: number;
  frames_unmatched_gps: number;
  detections_found: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface JobDetail extends JobSummary {
  gps_time_offset_sec: number;
  sample_interval_sec: number;
  confidence_threshold: number;
  dedup_radius_meters: number;
}

export interface JobRetryResponse {
  id: string;
  status: 'QUEUED';
  attempt_count: number;
  message: string;
}

export interface FrameDetection {
  id: string;
  job_id: string;
  video_id?: string;
  cleanup_task_id: string | null;
  frame_index: number;
  frame_pts_sec: number;
  timestamp_source: TimestampSource;
  frame_utc: string;
  waste_class: WasteClass;
  confidence: number;
  bbox: BoundingBox;
  evidence_image_url: string;
  video_url?: string;
  latitude: number | null;
  longitude: number | null;
  gps_match_status: GpsMatchStatus;
  is_synthetic_gps: true;
  detection_mode: DetectionMode;
  is_mock: boolean;
  model_name: string;
  model_version: string;
  policy_review_required: boolean;
}

export interface CleanupTask {
  id: string;
  primary_class: WasteClass;
  status: TaskStatus;
  latitude: number;
  longitude: number;
  is_synthetic_gps: true;
  detection_mode: DetectionMode;
  is_mock: boolean;
  detection_count: number;
  representative_detection_id: string | null;
  evidence_image_url: string | null;
  notes: string | null;
  first_seen_utc: string;
  last_seen_utc: string;
  updated_at: string;
}

export interface CleanupTaskDetail extends CleanupTask {
  detections: FrameDetection[];
}

export interface CleanupTaskUpdateRequest {
  status?: TaskStatus;
  notes?: string | null;
}

export interface UploadVideoInput {
  video: File;
  gps_csv: File;
  video_start_utc?: string;
  detection_mode?: DetectionMode;
  gps_time_offset_sec?: number;
  sample_interval_sec?: number;
  confidence_threshold?: number;
}

export interface ListJobsParams {
  status?: JobStatus;
}

export interface ListDetectionsParams {
  job_id?: string;
  task_id?: string;
  waste_class?: WasteClass;
  detection_mode?: DetectionMode;
}

export interface ListTasksParams {
  status?: TaskStatus;
  waste_class?: WasteClass;
  detection_mode?: DetectionMode;
  bbox?: string;
  from_utc?: string;
  to_utc?: string;
}
