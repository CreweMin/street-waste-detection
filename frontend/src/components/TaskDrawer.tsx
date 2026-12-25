import { useEffect, useState } from 'react';
import { ApiError, getCropImageUrl, updateTask } from '../api/client';
import {
  TASK_TRANSITIONS,
  type CleanupTask,
  type CleanupTaskDetail,
  type FrameDetection,
  type TaskStatus,
} from '../types/api';
import {
  DetectionModeBadge,
  GpsMatchBadge,
  PolicyReviewBadge,
  SyntheticGpsBadge,
  TaskStatusBadge,
  formatTaskStatus,
  formatUtc,
  formatWasteClass,
} from './Badges';

interface TaskDrawerProps {
  task: CleanupTaskDetail | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  onTaskUpdated: (updated: CleanupTask) => void;
}

export function TaskDrawer({
  task,
  loading,
  error,
  onClose,
  onTaskUpdated,
}: TaskDrawerProps) {
  const [status, setStatus] = useState<TaskStatus>('OPEN');
  const [notes, setNotes] = useState('');
  const [selectedDetectionId, setSelectedDetectionId] = useState<string | null>(null);
  const [imageError, setImageError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);

  useEffect(() => {
    if (!task) return;
    setStatus(task.status);
    setNotes(task.notes ?? '');
    setSelectedDetectionId(
      task.representative_detection_id ?? task.detections[0]?.id ?? null,
    );
    setImageError(false);
    setSaveError(null);
    setSaveSuccess(false);
  }, [task]);

  if (!task && !loading && !error) {
    return null;
  }

  const activeDetection: FrameDetection | null = task
    ? task.detections.find((d) => d.id === selectedDetectionId) ??
      task.detections[0] ??
      null
    : null;

  const cropDetectionId =
    activeDetection?.id ?? task?.representative_detection_id ?? null;

  const allowedStatuses: TaskStatus[] = task
    ? [task.status, ...TASK_TRANSITIONS[task.status]]
    : [];

  async function handleSave() {
    if (!task) return;
    setSaving(true);
    setSaveError(null);
    setSaveSuccess(false);

    try {
      const updated = await updateTask(task.id, {
        status,
        notes: notes.trim() === '' ? null : notes,
      });
      setSaveSuccess(true);
      onTaskUpdated(updated);
    } catch (err) {
      if (err instanceof ApiError) {
        setSaveError(`[${err.code}] ${err.message}`);
      } else if (err instanceof Error) {
        setSaveError(err.message);
      } else {
        setSaveError('Failed to save cleanup task updates.');
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="drawer-backdrop" onClick={onClose} role="presentation">
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Cleanup task details"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-header">
          <div>
            <h2>{task ? formatWasteClass(task.primary_class) : 'Task Details'}</h2>
            {task && <code className="drawer-id">{task.id}</code>}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Close detail drawer"
          >
            ✕ Close
          </button>
        </div>

        <div className="drawer-body">
          {loading && <p className="empty-state">Loading task detail…</p>}

          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}

          {task && (
            <>
              <div className="badge-row">
                <TaskStatusBadge status={task.status} />
                <SyntheticGpsBadge />
                <DetectionModeBadge mode={task.detection_mode} isMock={task.is_mock} />
                {activeDetection?.policy_review_required && <PolicyReviewBadge />}
              </div>

              <div className="notice notice-synthetic" role="note">
                <strong>Synthetic GPS Provenance:</strong> Coordinates (
                <code>
                  {task.latitude.toFixed(6)}, {task.longitude.toFixed(6)}
                </code>
                ) come from a synthetic CSV track and do not represent real-world GPS
                accuracy.
              </div>

              {task.is_mock && (
                <div className="notice notice-mock" role="note">
                  <strong>Mock Mode Output:</strong> Produced by deterministic test
                  detector — not real AI inference.
                </div>
              )}

              {activeDetection?.policy_review_required && (
                <div className="notice notice-policy" role="note">
                  <strong>Policy Review Required:</strong> Verify the object is discarded
                  on a public ground surface (not inside a bin, carried by a pedestrian, or
                  displayed by a shop).
                </div>
              )}

              <div className="evidence-panel">
                <h3>Evidence Crop</h3>
                {cropDetectionId && !imageError ? (
                  <img
                    className="evidence-img"
                    src={getCropImageUrl(cropDetectionId)}
                    alt={`Cropped evidence for ${formatWasteClass(
                      activeDetection?.waste_class ?? task.primary_class,
                    )}`}
                    onError={() => setImageError(true)}
                  />
                ) : (
                  <div className="evidence-placeholder">
                    {imageError
                      ? 'Evidence crop image could not be loaded (HTTP error or missing file).'
                      : 'No evidence crop available for this task.'}
                  </div>
                )}
              </div>

              {activeDetection && (
                <div className="detail-grid">
                  <div>
                    <span className="detail-label">Class</span>
                    <span className="detail-value">
                      {formatWasteClass(activeDetection.waste_class)}
                    </span>
                  </div>
                  <div>
                    <span className="detail-label">Confidence</span>
                    <span className="detail-value">
                      {(activeDetection.confidence * 100).toFixed(1)}%
                    </span>
                  </div>
                  <div>
                    <span className="detail-label">Frame UTC</span>
                    <span className="detail-value">
                      {formatUtc(activeDetection.frame_utc)}
                    </span>
                  </div>
                  <div>
                    <span className="detail-label">Timestamp Source</span>
                    <span className="detail-value">
                      <code>{activeDetection.timestamp_source}</code> (PTS{' '}
                      {activeDetection.frame_pts_sec.toFixed(2)}s)
                    </span>
                  </div>
                  <div>
                    <span className="detail-label">Model</span>
                    <span className="detail-value">
                      <code>
                        {activeDetection.model_name}@{activeDetection.model_version}
                      </code>
                    </span>
                  </div>
                  <div>
                    <span className="detail-label">GPS Match Status</span>
                    <span className="detail-value">
                      <GpsMatchBadge status={activeDetection.gps_match_status} />
                    </span>
                  </div>
                </div>
              )}

              <section className="drawer-section" aria-label="Task lifecycle controls">
                <h3>Cleanup Task Lifecycle</h3>
                <div className="field">
                  <label htmlFor="task-status-select">Status</label>
                  <select
                    id="task-status-select"
                    value={status}
                    onChange={(e) => setStatus(e.target.value as TaskStatus)}
                  >
                    {allowedStatuses.map((s) => (
                      <option key={s} value={s}>
                        {formatTaskStatus(s)}
                        {s === task.status ? ' (current)' : ''}
                      </option>
                    ))}
                  </select>
                  <span className="field-hint">
                    Allowed transitions from {formatTaskStatus(task.status)}:{' '}
                    {TASK_TRANSITIONS[task.status].map(formatTaskStatus).join(', ') || 'none'}
                  </span>
                </div>

                <div className="field">
                  <label htmlFor="task-notes">Operator Notes</label>
                  <textarea
                    id="task-notes"
                    rows={3}
                    placeholder="Add triage notes (e.g., confirmed litter, duplicate, false positive)…"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                  />
                </div>

                {saveError && (
                  <div className="alert alert-error" role="alert">
                    {saveError}
                  </div>
                )}
                {saveSuccess && (
                  <div className="alert alert-success" role="status">
                    Task updated and saved.
                  </div>
                )}

                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={saving}
                  onClick={handleSave}
                >
                  {saving ? 'Saving…' : 'Save Changes'}
                </button>
              </section>

              <section className="drawer-section" aria-label="Linked detections">
                <h3>Linked Detections ({task.detections.length})</h3>
                {task.detections.length === 0 ? (
                  <p className="empty-state">No linked detections returned.</p>
                ) : (
                  <ul className="detection-list">
                    {task.detections.map((det) => {
                      const isActive = det.id === activeDetection?.id;
                      return (
                        <li key={det.id}>
                          <button
                            type="button"
                            className={`detection-row ${isActive ? 'is-active' : ''}`}
                            onClick={() => {
                              setSelectedDetectionId(det.id);
                              setImageError(false);
                            }}
                          >
                            <div className="detection-row-main">
                              <strong>{formatWasteClass(det.waste_class)}</strong>
                              <span>{(det.confidence * 100).toFixed(1)}%</span>
                            </div>
                            <div className="detection-row-meta">
                              <span>{formatUtc(det.frame_utc)}</span>
                              <span>
                                <code>{det.timestamp_source}</code>
                              </span>
                              <GpsMatchBadge status={det.gps_match_status} />
                            </div>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
