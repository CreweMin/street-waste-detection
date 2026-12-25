import { useState } from 'react';
import { ApiError, retryJob } from '../api/client';
import type { JobSummary } from '../types/api';
import { DetectionModeBadge, JobStatusBadge, formatUtc } from './Badges';

interface JobListProps {
  jobs: JobSummary[];
  loading: boolean;
  error: string | null;
  onJobRetried: () => void;
}

export function JobList({ jobs, loading, error, onJobRetried }: JobListProps) {
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [retryError, setRetryError] = useState<string | null>(null);

  async function handleRetry(jobId: string) {
    setRetryError(null);
    setRetryingId(jobId);
    try {
      await retryJob(jobId);
      onJobRetried();
    } catch (err) {
      if (err instanceof ApiError) {
        setRetryError(`[${err.code}] ${err.message}`);
      } else if (err instanceof Error) {
        setRetryError(err.message);
      } else {
        setRetryError('Failed to retry job.');
      }
    } finally {
      setRetryingId(null);
    }
  }

  return (
    <section className="card" aria-labelledby="jobs-heading">
      <div className="card-header">
        <h2 id="jobs-heading">Processing Jobs</h2>
        <span className="count-pill">{jobs.length}</span>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      {retryError && (
        <div className="alert alert-error" role="alert">
          {retryError}
        </div>
      )}

      {loading && jobs.length === 0 ? (
        <p className="empty-state">Loading jobs…</p>
      ) : jobs.length === 0 ? (
        <p className="empty-state">No jobs yet. Upload a video and synthetic GPS CSV above.</p>
      ) : (
        <ul className="job-list">
          {jobs.map((job) => {
            const isFailed = job.status === 'FAILED';
            const isRetrying = retryingId === job.id;
            return (
              <li key={job.id} className={`job-item job-item-${job.status.toLowerCase()}`}>
                <div className="job-item-top">
                  <div className="job-badges">
                    <JobStatusBadge status={job.status} />
                    <DetectionModeBadge mode={job.detection_mode} isMock={job.is_mock} />
                  </div>
                  <code className="job-id" title={job.id}>
                    {job.id.slice(0, 8)}
                  </code>
                </div>

                <div className="job-metrics">
                  <span>
                    Sampled: <strong>{job.frames_sampled}</strong>
                  </span>
                  <span>
                    Unmatched GPS: <strong>{job.frames_unmatched_gps}</strong>
                  </span>
                  <span>
                    Detections: <strong>{job.detections_found}</strong>
                  </span>
                  <span>
                    Attempts: <strong>{job.attempt_count}</strong>
                  </span>
                </div>

                <div className="job-meta">
                  <span>
                    Model:{' '}
                    <code>
                      {job.model_name ?? 'pending'}
                      {job.model_version ? `@${job.model_version}` : ''}
                    </code>
                  </span>
                  <span>Created: {formatUtc(job.created_at)}</span>
                </div>

                {isFailed && (job.error_code || job.error_message) && (
                  <div className="job-error" role="alert">
                    {job.error_code && <strong>{job.error_code}: </strong>}
                    {job.error_message ?? 'Job failed.'}
                  </div>
                )}

                <div className="job-actions">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={!isFailed || isRetrying}
                    onClick={() => handleRetry(job.id)}
                    title={
                      isFailed
                        ? 'Clear partial detections/crops and re-queue this job'
                        : 'Retry is only available for FAILED jobs'
                    }
                  >
                    {isRetrying ? 'Retrying…' : 'Retry'}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
