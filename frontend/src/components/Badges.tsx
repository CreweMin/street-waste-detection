import type {
  DetectionMode,
  GpsMatchStatus,
  JobStatus,
  TaskStatus,
  WasteClass,
} from '../types/api';

const WASTE_CLASS_LABELS: Record<WasteClass, string> = {
  plastic_bottle: 'Plastic Bottle',
  cardboard: 'Cardboard',
  plastic_bag: 'Plastic Bag',
  other_litter: 'Other Litter',
};

const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  OPEN: 'Open',
  IN_PROGRESS: 'In Progress',
  RESOLVED: 'Resolved',
  DISMISSED: 'Dismissed',
};

const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  QUEUED: 'Queued',
  PROCESSING: 'Processing',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
};

export const TASK_STATUS_COLORS: Record<TaskStatus, string> = {
  OPEN: '#dc2626',
  IN_PROGRESS: '#d97706',
  RESOLVED: '#16a34a',
  DISMISSED: '#64748b',
};

export function formatWasteClass(wasteClass: WasteClass): string {
  return WASTE_CLASS_LABELS[wasteClass] ?? wasteClass;
}

export function formatTaskStatus(status: TaskStatus): string {
  return TASK_STATUS_LABELS[status] ?? status;
}

export function formatJobStatus(status: JobStatus): string {
  return JOB_STATUS_LABELS[status] ?? status;
}

export function formatUtc(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC');
}

export function SyntheticGpsBadge({ compact = false }: { compact?: boolean }) {
  return (
    <span
      className="badge badge-synthetic"
      title="Synthetic GPS CSV track — NOT real-world positioning accuracy"
    >
      {compact ? 'Synthetic GPS' : 'SYNTHETIC GPS'}
    </span>
  );
}

export function DetectionModeBadge({
  mode,
  isMock,
}: {
  mode: DetectionMode;
  isMock?: boolean;
}) {
  const mock = isMock ?? mode === 'mock';
  if (mock) {
    return (
      <span
        className="badge badge-mock"
        title="Deterministic mock detector output — NOT real AI inference"
      >
        MOCK MODE
      </span>
    );
  }
  return (
    <span
      className="badge badge-real"
      title="Real YOLO baseline detector — policy exclusions require human review"
    >
      REAL MODE
    </span>
  );
}

export function PolicyReviewBadge() {
  return (
    <span
      className="badge badge-policy"
      title="Generic pretrained detectors cannot guarantee exclusion of bins, pedestrians, or shop displays"
    >
      Policy Review Required
    </span>
  );
}

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  return (
    <span className={`badge badge-task-${status.toLowerCase()}`}>
      {formatTaskStatus(status)}
    </span>
  );
}

export function JobStatusBadge({ status }: { status: JobStatus }) {
  return (
    <span className={`badge badge-job-${status.toLowerCase()}`}>
      {formatJobStatus(status)}
    </span>
  );
}

export function GpsMatchBadge({ status }: { status: GpsMatchStatus }) {
  return (
    <span className={`badge badge-gps-${status}`}>
      GPS: {status}
    </span>
  );
}
