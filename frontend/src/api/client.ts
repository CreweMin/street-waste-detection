import type {
  CleanupTask,
  CleanupTaskDetail,
  CleanupTaskUpdateRequest,
  ErrorResponse,
  FrameDetection,
  HealthResponse,
  JobDetail,
  JobRetryResponse,
  JobSummary,
  ListDetectionsParams,
  ListJobsParams,
  ListResponse,
  ListTasksParams,
  UploadVideoInput,
  VideoSummary,
  VideoUploadResponse,
} from '../types/api';

const API_BASE = '/api';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId: string;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
    requestId = '',
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  if (typeof value !== 'object' || value === null || !('error' in value)) {
    return false;
  }
  const err = (value as { error: unknown }).error;
  return (
    typeof err === 'object' &&
    err !== null &&
    'code' in err &&
    'message' in err &&
    typeof (err as { code: unknown }).code === 'string' &&
    typeof (err as { message: unknown }).message === 'string'
  );
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      // Non-JSON error body; fall through to generic message.
    }

    if (isErrorResponse(payload)) {
      throw new ApiError(
        response.status,
        payload.error.code,
        payload.error.message,
        payload.error.details ?? {},
        payload.error.request_id ?? '',
      );
    }

    throw new ApiError(
      response.status,
      'INTERNAL_ERROR',
      response.statusText || `Request failed with HTTP ${response.status}`,
    );
  }

  return (await response.json()) as T;
}

function buildQuery(params?: Record<string, string | undefined>): string {
  if (!params) return '';
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') {
      search.set(key, value);
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/health');
}

export function uploadVideo(input: UploadVideoInput): Promise<VideoUploadResponse> {
  const form = new FormData();
  form.append('video', input.video);
  form.append('gps_csv', input.gps_csv);

  if (input.video_start_utc && input.video_start_utc.trim() !== '') {
    form.append('video_start_utc', input.video_start_utc.trim());
  }
  if (input.detection_mode) {
    form.append('detection_mode', input.detection_mode);
  }
  if (input.gps_time_offset_sec !== undefined) {
    form.append('gps_time_offset_sec', String(input.gps_time_offset_sec));
  }
  if (input.sample_interval_sec !== undefined) {
    form.append('sample_interval_sec', String(input.sample_interval_sec));
  }
  if (input.confidence_threshold !== undefined) {
    form.append('confidence_threshold', String(input.confidence_threshold));
  }

  return request<VideoUploadResponse>('/videos', {
    method: 'POST',
    body: form,
  });
}

export function listVideos(): Promise<ListResponse<VideoSummary>> {
  return request<ListResponse<VideoSummary>>('/videos');
}

export function listJobs(params?: ListJobsParams): Promise<ListResponse<JobSummary>> {
  const query = buildQuery(params ? { status: params.status } : undefined);
  return request<ListResponse<JobSummary>>(`/jobs${query}`);
}

export function getJob(jobId: string): Promise<JobDetail> {
  return request<JobDetail>(`/jobs/${encodeURIComponent(jobId)}`);
}

export function retryJob(jobId: string): Promise<JobRetryResponse> {
  return request<JobRetryResponse>(`/jobs/${encodeURIComponent(jobId)}/retry`, {
    method: 'POST',
  });
}

export function listDetections(
  params?: ListDetectionsParams,
): Promise<ListResponse<FrameDetection>> {
  const query = buildQuery(
    params
      ? {
          job_id: params.job_id,
          task_id: params.task_id,
          waste_class: params.waste_class,
          detection_mode: params.detection_mode,
        }
      : undefined,
  );
  return request<ListResponse<FrameDetection>>(`/detections${query}`);
}

export function listTasks(params?: ListTasksParams): Promise<ListResponse<CleanupTask>> {
  const query = buildQuery(
    params
      ? {
          status: params.status,
          waste_class: params.waste_class,
          detection_mode: params.detection_mode,
          bbox: params.bbox,
          from_utc: params.from_utc,
          to_utc: params.to_utc,
        }
      : undefined,
  );
  return request<ListResponse<CleanupTask>>(`/tasks${query}`);
}

export function getTask(taskId: string): Promise<CleanupTaskDetail> {
  return request<CleanupTaskDetail>(`/tasks/${encodeURIComponent(taskId)}`);
}

export function updateTask(
  taskId: string,
  payload: CleanupTaskUpdateRequest,
): Promise<CleanupTask> {
  return request<CleanupTask>(`/tasks/${encodeURIComponent(taskId)}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

export function getCropImageUrl(detectionId: string): string {
  return `${API_BASE}/media/crops/${encodeURIComponent(detectionId)}`;
}

export function getVideoStreamUrl(videoId: string): string {
  return `${API_BASE}/media/videos/${encodeURIComponent(videoId)}`;
}
