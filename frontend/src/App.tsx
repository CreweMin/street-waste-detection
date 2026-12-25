import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, getHealth, getTask, listJobs, listTasks } from './api/client';
import {
  DetectionModeBadge,
  SyntheticGpsBadge,
  TASK_STATUS_COLORS,
  formatTaskStatus,
  formatUtc,
  formatWasteClass,
} from './components/Badges';
import { JobList } from './components/JobList';
import { MapView } from './components/MapView';
import { TaskDrawer } from './components/TaskDrawer';
import { UploadForm } from './components/UploadForm';
import {
  TASK_STATUSES,
  WASTE_CLASSES,
  type CleanupTask,
  type CleanupTaskDetail,
  type JobSummary,
  type TaskStatus,
  type WasteClass,
} from './types/api';

const POLL_INTERVAL_MS = 3000;

function exportTasksToCsv(tasks: CleanupTask[]) {
  const headers = [
    'id',
    'primary_class',
    'status',
    'latitude',
    'longitude',
    'detection_mode',
    'is_mock',
    'is_synthetic_gps',
    'detection_count',
    'first_seen_utc',
    'last_seen_utc',
    'notes',
  ];
  const escapeCsv = (val: unknown) => {
    const s = val === null || val === undefined ? '' : String(val);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const rows = [
    headers.join(','),
    ...tasks.map((t) =>
      headers.map((h) => escapeCsv(t[h as keyof CleanupTask])).join(','),
    ),
  ];
  const blob = new Blob([rows.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `cleanup_tasks_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export function App() {
  const [healthStatus, setHealthStatus] = useState<'ok' | 'offline' | 'checking'>('checking');
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsError, setJobsError] = useState<string | null>(null);

  const [allTasks, setAllTasks] = useState<CleanupTask[]>([]);
  const [tasksLoading, setTasksLoading] = useState(true);
  const [tasksError, setTasksError] = useState<string | null>(null);

  // Filter controls matching municipal 3-column layout
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [statusFilter, setStatusFilter] = useState<TaskStatus | ''>('');
  const [selectedClasses, setSelectedClasses] = useState<Set<WasteClass>>(
    () => new Set(WASTE_CLASSES),
  );

  // Modals for Upload & Jobs (keeps map full-screen!)
  const [activeModal, setActiveModal] = useState<'upload' | 'jobs' | null>(null);

  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [selectedTaskDetail, setSelectedTaskDetail] = useState<CleanupTaskDetail | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState<string | null>(null);

  const fetchHealth = useCallback(async () => {
    try {
      const health = await getHealth();
      setHealthStatus(health.status === 'ok' ? 'ok' : 'offline');
    } catch {
      setHealthStatus('offline');
    }
  }, []);

  const fetchJobs = useCallback(async () => {
    try {
      const res = await listJobs();
      setJobs(res.items);
      setJobsError(null);
    } catch (err) {
      setJobsError(
        err instanceof ApiError
          ? `[${err.code}] ${err.message}`
          : err instanceof Error
            ? err.message
            : 'Unable to load jobs.',
      );
    } finally {
      setJobsLoading(false);
    }
  }, []);

  const fetchTasks = useCallback(async () => {
    try {
      const res = await listTasks({
        status: statusFilter || undefined,
        from_utc: fromDate ? `${fromDate}T00:00:00Z` : undefined,
        to_utc: toDate ? `${toDate}T23:59:59Z` : undefined,
      });
      setAllTasks(res.items);
      setTasksError(null);
    } catch (err) {
      setTasksError(
        err instanceof ApiError
          ? `[${err.code}] ${err.message}`
          : err instanceof Error
            ? err.message
            : 'Unable to load cleanup tasks.',
      );
    } finally {
      setTasksLoading(false);
    }
  }, [statusFilter, fromDate, toDate]);

  const refreshAll = useCallback(() => {
    void fetchHealth();
    void fetchJobs();
    void fetchTasks();
  }, [fetchHealth, fetchJobs, fetchTasks]);

  useEffect(() => {
    void fetchHealth();
    void fetchJobs();
  }, [fetchHealth, fetchJobs]);

  useEffect(() => {
    setTasksLoading(true);
    void fetchTasks();
  }, [fetchTasks]);

  const hasActiveJobs = useMemo(
    () => jobs.some((job) => job.status === 'QUEUED' || job.status === 'PROCESSING'),
    [jobs],
  );

  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = window.setInterval(() => {
      void fetchJobs();
      void fetchTasks();
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs, fetchJobs, fetchTasks]);

  const visibleTasks = useMemo(
    () => allTasks.filter((t) => selectedClasses.has(t.primary_class)),
    [allTasks, selectedClasses],
  );

  const toggleClass = (cls: WasteClass) => {
    setSelectedClasses((prev) => {
      const next = new Set(prev);
      if (next.has(cls)) next.delete(cls);
      else next.add(cls);
      return next;
    });
  };

  const handleSelectTask = useCallback(async (task: CleanupTask) => {
    setSelectedTaskId(task.id);
    setSelectedTaskDetail(null);
    setDrawerError(null);
    setDrawerLoading(true);
    try {
      const detail = await getTask(task.id);
      setSelectedTaskDetail(detail);
    } catch (err) {
      setDrawerError(
        err instanceof ApiError
          ? `[${err.code}] ${err.message}`
          : err instanceof Error
            ? err.message
            : 'Unable to load task details.',
      );
    } finally {
      setDrawerLoading(false);
    }
  }, []);

  const handleCloseDrawer = useCallback(() => {
    setSelectedTaskId(null);
    setSelectedTaskDetail(null);
    setDrawerError(null);
  }, []);

  const handleTaskUpdated = useCallback(
    async (updated: CleanupTask) => {
      setAllTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      void fetchTasks();
      try {
        const refreshed = await getTask(updated.id);
        setSelectedTaskDetail(refreshed);
      } catch {
        setSelectedTaskDetail((prev) => (prev ? { ...prev, ...updated } : null));
      }
    },
    [fetchTasks],
  );

  const failedJobsCount = useMemo(
    () => jobs.filter((j) => j.status === 'FAILED').length,
    [jobs],
  );

  return (
    <div className="viewport-app">
      {/* Slim top navigation bar */}
      <header className="topbar">
        <div className="topbar-left">
          <strong className="brand">Street Waste Detection</strong>
          <SyntheticGpsBadge compact />
          {hasActiveJobs && <span className="polling-pill">Auto-refreshing…</span>}
        </div>
        <div className="topbar-right">
          <span className={`health-pill health-${healthStatus}`}>
            <span className="health-dot" />
            {healthStatus === 'ok'
              ? 'API Healthy'
              : healthStatus === 'checking'
                ? 'Checking…'
                : 'Offline'}
          </span>
          <button
            type="button"
            className="btn btn-teal btn-sm"
            onClick={() => setActiveModal('upload')}
          >
            + Upload
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setActiveModal('jobs')}
          >
            Jobs ({jobs.length}){failedJobsCount > 0 ? ` · ${failedJobsCount}!` : ''}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={refreshAll}
            title="Refresh data"
          >
            ↻
          </button>
        </div>
      </header>

      {/* Main 3-column full-viewport workspace */}
      <div className="map-workspace">
        {/* Left collapsible filter + incident list panel */}
        {sidebarOpen ? (
          <aside className="left-panel" aria-label="Filters and task list">
            <div className="left-filters">
              <div className="date-row">
                <label>
                  <span>From:</span>
                  <input
                    type="date"
                    value={fromDate}
                    onChange={(e) => setFromDate(e.target.value)}
                  />
                </label>
                <label>
                  <span>To:</span>
                  <input
                    type="date"
                    value={toDate}
                    onChange={(e) => setToDate(e.target.value)}
                  />
                </label>
              </div>

              <div className="filter-columns">
                <fieldset className="filter-group">
                  <legend>Status:</legend>
                  <label className="filter-option">
                    <input
                      type="radio"
                      name="statusFilter"
                      checked={statusFilter === ''}
                      onChange={() => setStatusFilter('')}
                    />
                    <span>All</span>
                  </label>
                  {TASK_STATUSES.map((s) => (
                    <label key={s} className="filter-option">
                      <input
                        type="radio"
                        name="statusFilter"
                        checked={statusFilter === s}
                        onChange={() => setStatusFilter(s)}
                      />
                      <span>{formatTaskStatus(s)}</span>
                    </label>
                  ))}
                </fieldset>

                <fieldset className="filter-group">
                  <legend>Waste Type:</legend>
                  {WASTE_CLASSES.map((c) => (
                    <label key={c} className="filter-option">
                      <input
                        type="checkbox"
                        checked={selectedClasses.has(c)}
                        onChange={() => toggleClass(c)}
                      />
                      <span>{formatWasteClass(c)}</span>
                    </label>
                  ))}
                </fieldset>
              </div>

              <div className="filter-actions">
                <button
                  type="button"
                  className="btn btn-teal btn-update"
                  onClick={() => void fetchTasks()}
                >
                  Update
                </button>
                <button
                  type="button"
                  className="btn btn-teal-icon"
                  title="Export visible tasks to CSV"
                  aria-label="Export CSV"
                  onClick={() => exportTasksToCsv(visibleTasks)}
                >
                  ↑
                </button>
              </div>
            </div>

            <div className="left-list-header">
              <span>Total: <strong>{visibleTasks.length}</strong></span>
              <button
                type="button"
                className="collapse-btn"
                onClick={() => setSidebarOpen(false)}
                title="Collapse sidebar"
                aria-label="Collapse sidebar"
              >
                ←
              </button>
            </div>

            {tasksError && (
              <div className="alert alert-error" style={{ margin: '8px' }} role="alert">
                {tasksError}
              </div>
            )}

            <div className="incident-list">
              {tasksLoading && visibleTasks.length === 0 ? (
                <p className="empty-state">Loading tasks…</p>
              ) : visibleTasks.length === 0 ? (
                <p className="empty-state">
                  No tasks match current filters. Click <strong>+ Upload</strong> to process
                  a video.
                </p>
              ) : (
                visibleTasks.map((task) => {
                  const isActive = task.id === selectedTaskId;
                  return (
                    <button
                      key={task.id}
                      type="button"
                      className={`incident-card ${isActive ? 'is-selected' : ''}`}
                      onClick={() => void handleSelectTask(task)}
                    >
                      <div className="incident-title-row">
                        <span
                          className="incident-dot"
                          style={{ backgroundColor: TASK_STATUS_COLORS[task.status] }}
                        />
                        <strong className="incident-title">
                          {formatWasteClass(task.primary_class)}
                        </strong>
                        <span className="incident-count">×{task.detection_count}</span>
                      </div>
                      <div className="incident-coords">
                        {task.latitude.toFixed(5)}, {task.longitude.toFixed(5)}
                      </div>
                      <div className="incident-time">{formatUtc(task.last_seen_utc)}</div>
                      <div className="badge-row" style={{ marginTop: 4 }}>
                        <DetectionModeBadge mode={task.detection_mode} isMock={task.is_mock} />
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </aside>
        ) : (
          <button
            type="button"
            className="expand-sidebar-btn"
            onClick={() => setSidebarOpen(true)}
            title="Expand sidebar"
            aria-label="Expand sidebar"
          >
            →
          </button>
        )}

        {/* Center full-height map */}
        <main className="center-map">
          <MapView
            tasks={visibleTasks}
            selectedTaskId={selectedTaskId}
            onSelectTask={(task) => void handleSelectTask(task)}
          />
        </main>

        {/* Right docked detail panel (appears on marker/card click) */}
        <TaskDrawer
          task={selectedTaskDetail}
          loading={drawerLoading}
          error={drawerError}
          onClose={handleCloseDrawer}
          onTaskUpdated={(updated) => void handleTaskUpdated(updated)}
        />
      </div>

      {/* Modal for Upload Form */}
      {activeModal === 'upload' && (
        <div
          className="modal-backdrop"
          onClick={() => setActiveModal(null)}
          role="presentation"
        >
          <div
            className="modal-dialog"
            role="dialog"
            aria-modal="true"
            aria-label="Upload video and GPS CSV"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              className="modal-close"
              onClick={() => setActiveModal(null)}
              aria-label="Close modal"
            >
              ✕
            </button>
            <UploadForm
              onUploaded={() => {
                void fetchJobs();
                setActiveModal('jobs');
              }}
            />
          </div>
        </div>
      )}

      {/* Modal for Processing Jobs */}
      {activeModal === 'jobs' && (
        <div
          className="modal-backdrop"
          onClick={() => setActiveModal(null)}
          role="presentation"
        >
          <div
            className="modal-dialog modal-dialog-wide"
            role="dialog"
            aria-modal="true"
            aria-label="Processing jobs"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              className="modal-close"
              onClick={() => setActiveModal(null)}
              aria-label="Close modal"
            >
              ✕
            </button>
            <JobList
              jobs={jobs}
              loading={jobsLoading}
              error={jobsError}
              onJobRetried={() => {
                void fetchJobs();
                void fetchTasks();
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
