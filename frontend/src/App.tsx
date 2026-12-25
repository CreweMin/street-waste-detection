import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, getHealth, getTask, listJobs, listTasks } from './api/client';
import {
  DetectionModeBadge,
  SyntheticGpsBadge,
  TaskStatusBadge,
  formatTaskStatus,
  formatUtc,
  formatWasteClass,
} from './components/Badges';
import { JobList } from './components/JobList';
import { MapView } from './components/MapView';
import { TaskDrawer } from './components/TaskDrawer';
import { UploadForm } from './components/UploadForm';
import {
  DETECTION_MODES,
  TASK_STATUSES,
  WASTE_CLASSES,
  type CleanupTask,
  type CleanupTaskDetail,
  type DetectionMode,
  type JobSummary,
  type TaskStatus,
  type WasteClass,
} from './types/api';

const POLL_INTERVAL_MS = 3000;

export function App() {
  const [healthStatus, setHealthStatus] = useState<'ok' | 'offline' | 'checking'>('checking');
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsError, setJobsError] = useState<string | null>(null);

  const [tasks, setTasks] = useState<CleanupTask[]>([]);
  const [tasksLoading, setTasksLoading] = useState(true);
  const [tasksError, setTasksError] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState<TaskStatus | ''>('');
  const [classFilter, setClassFilter] = useState<WasteClass | ''>('');
  const [modeFilter, setModeFilter] = useState<DetectionMode | ''>('');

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
      if (err instanceof ApiError) {
        setJobsError(`[${err.code}] ${err.message}`);
      } else if (err instanceof Error) {
        setJobsError(err.message);
      } else {
        setJobsError('Unable to load jobs.');
      }
    } finally {
      setJobsLoading(false);
    }
  }, []);

  const fetchTasks = useCallback(async () => {
    try {
      const res = await listTasks({
        status: statusFilter || undefined,
        waste_class: classFilter || undefined,
        detection_mode: modeFilter || undefined,
      });
      setTasks(res.items);
      setTasksError(null);
    } catch (err) {
      if (err instanceof ApiError) {
        setTasksError(`[${err.code}] ${err.message}`);
      } else if (err instanceof Error) {
        setTasksError(err.message);
      } else {
        setTasksError('Unable to load cleanup tasks.');
      }
    } finally {
      setTasksLoading(false);
    }
  }, [statusFilter, classFilter, modeFilter]);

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

  const handleSelectTask = useCallback(async (task: CleanupTask) => {
    setSelectedTaskId(task.id);
    setSelectedTaskDetail(null);
    setDrawerError(null);
    setDrawerLoading(true);
    try {
      const detail = await getTask(task.id);
      setSelectedTaskDetail(detail);
    } catch (err) {
      if (err instanceof ApiError) {
        setDrawerError(`[${err.code}] ${err.message}`);
      } else if (err instanceof Error) {
        setDrawerError(err.message);
      } else {
        setDrawerError('Unable to load cleanup task details.');
      }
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
      setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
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

  const stats = useMemo(() => {
    let open = 0;
    let inProgress = 0;
    let resolved = 0;
    let mockCount = 0;
    for (const task of tasks) {
      if (task.status === 'OPEN') open += 1;
      if (task.status === 'IN_PROGRESS') inProgress += 1;
      if (task.status === 'RESOLVED') resolved += 1;
      if (task.is_mock) mockCount += 1;
    }
    return { total: tasks.length, open, inProgress, resolved, mockCount };
  }, [tasks]);

  return (
    <div className="app-shell">
      <div className="provenance-banner" role="banner">
        <div className="provenance-banner-inner">
          <SyntheticGpsBadge />
          <span>
            MVP uses <strong>synthetic UTC GPS CSV tracks</strong> — coordinates are not
            real-world positioning accuracy. <strong>Mock mode</strong> detections are for
            integration testing only, and <strong>real mode</strong> uses a baseline
            pretrained detector requiring policy review.
          </span>
        </div>
      </div>

      <header className="app-header">
        <div>
          <h1>Street Waste Detection</h1>
          <p className="subtitle">MVP Operations Console · Map &amp; Cleanup Task Triage</p>
        </div>
        <div className="header-actions">
          <span
            className={`health-pill health-${healthStatus}`}
            title="Backend API /api/health status"
          >
            <span className="health-dot" />
            {healthStatus === 'ok'
              ? 'API Healthy'
              : healthStatus === 'checking'
                ? 'Checking API…'
                : 'API Unreachable'}
          </span>
          {hasActiveJobs && (
            <span className="polling-pill" title="Auto-refreshing every 3s while jobs run">
              Auto-refreshing…
            </span>
          )}
          <button type="button" className="btn btn-secondary btn-sm" onClick={refreshAll}>
            Refresh
          </button>
        </div>
      </header>

      <main className="layout">
        <aside className="sidebar">
          <UploadForm
            onUploaded={() => {
              void fetchJobs();
            }}
          />
          <JobList
            jobs={jobs}
            loading={jobsLoading}
            error={jobsError}
            onJobRetried={() => {
              void fetchJobs();
              void fetchTasks();
            }}
          />
        </aside>

        <div className="workspace">
          <section className="card map-card" aria-labelledby="map-heading">
            <div className="card-header map-header">
              <div>
                <h2 id="map-heading">Cleanup Task Map</h2>
                <div className="badge-row">
                  <SyntheticGpsBadge compact />
                  {stats.mockCount > 0 && (
                    <DetectionModeBadge mode="mock" isMock />
                  )}
                </div>
              </div>

              <div className="filters" aria-label="Task filters">
                <select
                  aria-label="Filter by task status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value as TaskStatus | '')}
                >
                  <option value="">All Statuses</option>
                  {TASK_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {formatTaskStatus(s)}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Filter by waste class"
                  value={classFilter}
                  onChange={(e) => setClassFilter(e.target.value as WasteClass | '')}
                >
                  <option value="">All Classes</option>
                  {WASTE_CLASSES.map((c) => (
                    <option key={c} value={c}>
                      {formatWasteClass(c)}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Filter by detection mode"
                  value={modeFilter}
                  onChange={(e) => setModeFilter(e.target.value as DetectionMode | '')}
                >
                  <option value="">All Modes</option>
                  {DETECTION_MODES.map((m) => (
                    <option key={m} value={m}>
                      {m === 'mock' ? 'Mock Mode' : 'Real Mode'}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="kpi-strip">
              <div className="kpi">
                <span className="kpi-label">Visible Tasks</span>
                <span className="kpi-value">{stats.total}</span>
              </div>
              <div className="kpi">
                <span className="kpi-label">Open</span>
                <span className="kpi-value kpi-open">{stats.open}</span>
              </div>
              <div className="kpi">
                <span className="kpi-label">In Progress</span>
                <span className="kpi-value kpi-in-progress">{stats.inProgress}</span>
              </div>
              <div className="kpi">
                <span className="kpi-label">Resolved</span>
                <span className="kpi-value kpi-resolved">{stats.resolved}</span>
              </div>
              <div className="kpi">
                <span className="kpi-label">Mock Tasks</span>
                <span className="kpi-value kpi-mock">{stats.mockCount}</span>
              </div>
            </div>

            {tasksError && (
              <div className="alert alert-error" role="alert">
                {tasksError}
              </div>
            )}

            <MapView
              tasks={tasks}
              selectedTaskId={selectedTaskId}
              onSelectTask={(task) => {
                void handleSelectTask(task);
              }}
            />
          </section>

          <section className="card" aria-labelledby="tasks-heading">
            <div className="card-header">
              <h2 id="tasks-heading">Cleanup Tasks</h2>
              <span className="count-pill">{tasks.length}</span>
            </div>

            {tasksLoading && tasks.length === 0 ? (
              <p className="empty-state">Loading cleanup tasks…</p>
            ) : tasks.length === 0 ? (
              <p className="empty-state">
                No cleanup tasks match the current filters. Run a processing job or clear
                filters.
              </p>
            ) : (
              <div className="table-wrap">
                <table className="task-table">
                  <thead>
                    <tr>
                      <th>Class</th>
                      <th>Status</th>
                      <th>Provenance</th>
                      <th>Synthetic Coords</th>
                      <th>Count</th>
                      <th>Last Seen</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tasks.map((task) => (
                      <tr
                        key={task.id}
                        className={task.id === selectedTaskId ? 'is-selected' : undefined}
                      >
                        <td>
                          <strong>{formatWasteClass(task.primary_class)}</strong>
                        </td>
                        <td>
                          <TaskStatusBadge status={task.status} />
                        </td>
                        <td>
                          <div className="badge-row">
                            <SyntheticGpsBadge compact />
                            <DetectionModeBadge
                              mode={task.detection_mode}
                              isMock={task.is_mock}
                            />
                          </div>
                        </td>
                        <td>
                          <code>
                            {task.latitude.toFixed(5)}, {task.longitude.toFixed(5)}
                          </code>
                        </td>
                        <td>{task.detection_count}</td>
                        <td>{formatUtc(task.last_seen_utc)}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              void handleSelectTask(task);
                            }}
                          >
                            Inspect
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </main>

      <TaskDrawer
        task={selectedTaskDetail}
        loading={drawerLoading}
        error={drawerError}
        onClose={handleCloseDrawer}
        onTaskUpdated={(updated) => {
          void handleTaskUpdated(updated);
        }}
      />
    </div>
  );
}

export default App;
