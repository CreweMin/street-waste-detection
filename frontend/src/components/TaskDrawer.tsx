import { useEffect, useRef, useState } from 'react';
import { ApiError, getCropImageUrl, getVideoStreamUrl, updateTask } from '../api/client';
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
  const [mediaTab, setMediaTab] = useState<'video' | 'crop'>('crop');
  const [imageError, setImageError] = useState(false);
  const [videoError, setVideoError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    if (!task) return;
    setStatus(task.status);
    setNotes(task.notes ?? '');
    const initialDet =
      task.detections.find((d) => d.id === task.representative_detection_id) ??
      task.detections[0] ??
      null;
    setSelectedDetectionId(initialDet?.id ?? null);
    setMediaTab(initialDet?.video_url || initialDet?.video_id ? 'video' : 'crop');
    setImageError(false);
    setVideoError(false);
    setSaveError(null);
    setSaveSuccess(false);
  }, [task]);

  const activeDetection: FrameDetection | null = task
    ? task.detections.find((d) => d.id === selectedDetectionId) ??
      task.detections[0] ??
      null
    : null;

  const videoUrl = activeDetection?.video_url
    ? activeDetection.video_url
    : activeDetection?.video_id
      ? getVideoStreamUrl(activeDetection.video_id)
      : null;

  useEffect(() => {
    const el = videoRef.current;
    if (!el || !activeDetection || mediaTab !== 'video') return;
    const seek = () => {
      try {
        el.currentTime = Math.max(0, activeDetection.frame_pts_sec || 0);
      } catch {
        // Ignore seek errors before metadata is ready
      }
    };
    if (el.readyState >= 1) {
      seek();
    } else {
      el.addEventListener('loadedmetadata', seek, { once: true });
      return () => el.removeEventListener('loadedmetadata', seek);
    }
  }, [activeDetection, mediaTab, videoUrl]);

  if (!task && !loading && !error) {
    return null;
  }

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
    <aside className="right-panel" aria-label="Cleanup task details">
      <div className="right-panel-top">
        {mediaTab === 'video' && videoUrl && !videoError ? (
          <div className="media-stage">
            <video
              ref={videoRef}
              key={videoUrl}
              className="media-video"
              src={videoUrl}
              controls
              preload="metadata"
              onError={() => setVideoError(true)}
            />
            {activeDetection && (
              <div className="media-timestamp-chip">
                PTS {activeDetection.frame_pts_sec.toFixed(2)}s
              </div>
            )}
          </div>
        ) : (
          <div className="media-stage">
            {cropDetectionId && !imageError ? (
              <img
                className="media-crop"
                src={getCropImageUrl(cropDetectionId)}
                alt={`Cropped evidence for ${formatWasteClass(
                  activeDetection?.waste_class ?? task?.primary_class ?? 'other_litter',
                )}`}
                onError={() => setImageError(true)}
              />
            ) : (
              <div className="media-placeholder">
                {imageError || videoError
                  ? 'Media could not be loaded.'
                  : 'No evidence media available.'}
              </div>
            )}
          </div>
        )}

        <div className="media-tabs">
          <div className="media-tab-group">
            <button
              type="button"
              className={`media-tab ${mediaTab === 'video' ? 'is-active' : ''}`}
              disabled={!videoUrl}
              onClick={() => {
                setVideoError(false);
                setMediaTab('video');
              }}
            >
              ▶ Video
            </button>
            <button
              type="button"
              className={`media-tab ${mediaTab === 'crop' ? 'is-active' : ''}`}
              onClick={() => {
                setImageError(false);
                setMediaTab('crop');
              }}
            >
              ▣ Evidence Crop
            </button>
          </div>
          <button
            type="button"
            className="icon-close-btn"
            onClick={onClose}
            aria-label="Close detail panel"
            title="Close"
          >
            ✕
          </button>
        </div>
      </div>

      <div className="right-panel-body">
        {loading && <p className="empty-state">Loading task detail…</p>}

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        {task && (
          <>
            <div className="info-rows">
              <div className="info-row">
                <span className="info-icon" aria-hidden="true">🧾</span>
                <div className="info-content">
                  <strong>
                    {task.id.slice(0, 8)} – {formatTaskStatus(task.status)}
                  </strong>
                  <div className="badge-row" style={{ marginTop: 4 }}>
                    <TaskStatusBadge status={task.status} />
                    <SyntheticGpsBadge compact />
                    <DetectionModeBadge mode={task.detection_mode} isMock={task.is_mock} />
                  </div>
                </div>
              </div>

              <div className="info-row">
                <span className="info-icon" aria-hidden="true">☰</span>
                <div className="info-content">
                  {formatWasteClass(task.primary_class)}
                  {task.detection_count > 1 && (
                    <span className="muted-inline"> · {task.detection_count} detections</span>
                  )}
                </div>
              </div>

              <div className="info-row">
                <span className="info-icon" aria-hidden="true">🕒</span>
                <div className="info-content">
                  {formatUtc(activeDetection?.frame_utc ?? task.last_seen_utc)}
                </div>
              </div>

              <div className="info-row">
                <span className="info-icon" aria-hidden="true">⊕</span>
                <div className="info-content">
                  <code>
                    {task.latitude.toFixed(6)}, {task.longitude.toFixed(6)}
                  </code>
                  {activeDetection && (
                    <div style={{ marginTop: 4 }}>
                      <GpsMatchBadge status={activeDetection.gps_match_status} />
                    </div>
                  )}
                </div>
              </div>

              {activeDetection && (
                <>
                  <div className="info-row">
                    <span className="info-icon" aria-hidden="true">🎯</span>
                    <div className="info-content">
                      <strong>{(activeDetection.confidence * 100).toFixed(1)}%</strong>
                      <span className="muted-inline">
                        {' '}confidence ·{' '}
                        <code>
                          {activeDetection.model_name}@{activeDetection.model_version}
                        </code>
                      </span>
                    </div>
                  </div>
                  <div className="info-row">
                    <span className="info-icon" aria-hidden="true">⏱</span>
                    <div className="info-content muted-text">
                      Source: <code>{activeDetection.timestamp_source}</code> (frame #
                      {activeDetection.frame_index}, PTS {activeDetection.frame_pts_sec.toFixed(2)}s)
                    </div>
                  </div>
                </>
              )}
            </div>

            {activeDetection?.policy_review_required && (
              <div className="notice notice-policy" role="note">
                <PolicyReviewBadge /> Confirm litter is discarded on public ground (not in
                a bin, held, or displayed).
              </div>
            )}

            <section className="panel-section">
              <h3>Update Status</h3>
              <div className="field">
                <select
                  id="task-status-select"
                  aria-label="Task status"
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
              </div>
              <div className="field">
                <textarea
                  id="task-notes"
                  rows={2}
                  placeholder="Operator notes…"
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
                  Saved.
                </div>
              )}
              <button
                type="button"
                className="btn btn-teal btn-block"
                disabled={saving}
                onClick={handleSave}
              >
                {saving ? 'Saving…' : 'Save Update'}
              </button>
            </section>

            {task.detections.length > 1 && (
              <section className="panel-section">
                <h3>Linked Detections ({task.detections.length})</h3>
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
                            setVideoError(false);
                          }}
                        >
                          <div className="detection-row-main">
                            <strong>{formatWasteClass(det.waste_class)}</strong>
                            <span>{(det.confidence * 100).toFixed(1)}%</span>
                          </div>
                          <div className="detection-row-meta">
                            <span>{formatUtc(det.frame_utc)}</span>
                            <span>PTS {det.frame_pts_sec.toFixed(1)}s</span>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
