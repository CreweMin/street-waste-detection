import { useState, type FormEvent } from 'react';
import { ApiError, uploadVideo } from '../api/client';
import type { DetectionMode, VideoUploadResponse } from '../types/api';

interface UploadFormProps {
  onUploaded: (response: VideoUploadResponse) => void;
}

export function UploadForm({ onUploaded }: UploadFormProps) {
  const [videoFile, setVideoFile] = useState<File | null>(null);
  const [gpsCsvFile, setGpsCsvFile] = useState<File | null>(null);
  const [videoStartUtc, setVideoStartUtc] = useState('');
  const [gpsTimeOffsetSec, setGpsTimeOffsetSec] = useState('0.0');
  const [detectionMode, setDetectionMode] = useState<DetectionMode>('mock');
  const [sampleIntervalSec, setSampleIntervalSec] = useState('1.0');
  const [confidenceThreshold, setConfidenceThreshold] = useState('0.35');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [successInfo, setSuccessInfo] = useState<VideoUploadResponse | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMsg(null);
    setErrorCode(null);
    setSuccessInfo(null);

    if (!videoFile) {
      setErrorMsg('Please select an .mp4 video file.');
      return;
    }
    if (!gpsCsvFile) {
      setErrorMsg('Please select a synthetic GPS .csv file.');
      return;
    }

    const offset = Number(gpsTimeOffsetSec);
    const interval = Number(sampleIntervalSec);
    const threshold = Number(confidenceThreshold);

    if (Number.isNaN(offset)) {
      setErrorMsg('GPS time offset must be a valid number.');
      return;
    }
    if (Number.isNaN(interval) || interval <= 0) {
      setErrorMsg('Sample interval must be greater than 0 seconds.');
      return;
    }
    if (Number.isNaN(threshold) || threshold < 0 || threshold > 1) {
      setErrorMsg('Confidence threshold must be between 0.0 and 1.0.');
      return;
    }

    setSubmitting(true);
    try {
      const response = await uploadVideo({
        video: videoFile,
        gps_csv: gpsCsvFile,
        video_start_utc: videoStartUtc.trim() || undefined,
        detection_mode: detectionMode,
        gps_time_offset_sec: offset,
        sample_interval_sec: interval,
        confidence_threshold: threshold,
      });
      setSuccessInfo(response);
      onUploaded(response);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorCode(err.code);
        setErrorMsg(err.message);
      } else if (err instanceof Error) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg('Upload failed due to an unexpected error.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="card" aria-labelledby="upload-heading">
      <div className="card-header">
        <h2 id="upload-heading">Upload Video &amp; Synthetic GPS</h2>
      </div>

      <div className="notice notice-synthetic" role="note">
        <strong>Synthetic GPS Notice:</strong> Uploaded CSV tracks are always tagged{' '}
        <code>is_synthetic_gps=true</code> (<code>synthetic_csv</code>). Do not interpret
        coordinates as real-world positioning accuracy.
      </div>

      <form className="upload-form" onSubmit={handleSubmit} noValidate>
        <div className="field">
          <label htmlFor="video-file">
            Road-Scene Video (<code>.mp4</code>) *
          </label>
          <input
            id="video-file"
            type="file"
            accept=".mp4,video/mp4"
            onChange={(e) => setVideoFile(e.target.files?.[0] ?? null)}
            required
          />
          {videoFile && <span className="field-hint">{videoFile.name}</span>}
        </div>

        <div className="field">
          <label htmlFor="gps-csv-file">
            Synthetic UTC GPS Track (<code>.csv</code>) *
          </label>
          <input
            id="gps-csv-file"
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => setGpsCsvFile(e.target.files?.[0] ?? null)}
            required
          />
          <span className="field-hint">
            Required columns: <code>timestamp_utc,latitude,longitude</code>
          </span>
        </div>

        <div className="field">
          <label htmlFor="video-start-utc">Video Start UTC (optional)</label>
          <input
            id="video-start-utc"
            type="text"
            placeholder="2026-12-25T08:00:00Z"
            value={videoStartUtc}
            onChange={(e) => setVideoStartUtc(e.target.value)}
          />
          <span className="field-hint">
            ISO 8601 UTC. Required if MP4 container lacks UTC start metadata.
          </span>
        </div>

        <div className="field-row">
          <div className="field">
            <label htmlFor="gps-offset">GPS Offset (sec)</label>
            <input
              id="gps-offset"
              type="number"
              step="0.1"
              value={gpsTimeOffsetSec}
              onChange={(e) => setGpsTimeOffsetSec(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="sample-interval">Sample Interval (sec)</label>
            <input
              id="sample-interval"
              type="number"
              step="0.1"
              min="0.1"
              value={sampleIntervalSec}
              onChange={(e) => setSampleIntervalSec(e.target.value)}
            />
          </div>
        </div>

        <div className="field-row">
          <div className="field">
            <label htmlFor="detection-mode">Detection Mode</label>
            <select
              id="detection-mode"
              value={detectionMode}
              onChange={(e) => setDetectionMode(e.target.value as DetectionMode)}
            >
              <option value="mock">mock (Deterministic test mode)</option>
              <option value="real">real (Baseline YOLO detector)</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="confidence-threshold">Confidence Threshold</label>
            <input
              id="confidence-threshold"
              type="number"
              step="0.05"
              min="0"
              max="1"
              value={confidenceThreshold}
              onChange={(e) => setConfidenceThreshold(e.target.value)}
            />
          </div>
        </div>

        {detectionMode === 'mock' ? (
          <div className="notice notice-mock" role="note">
            <strong>Mock Mode:</strong> Generates deterministic predefined detections for
            software integration and UI testing only — <em>not</em> real AI inference.
          </div>
        ) : (
          <div className="notice notice-policy" role="note">
            <strong>Real Mode Limitation:</strong> Runs a generic pretrained YOLO baseline.
            It cannot natively exclude bins, pedestrians, or shop displays; outputs are
            flagged <em>Policy Review Required</em>.
          </div>
        )}

        {errorMsg && (
          <div className="alert alert-error" role="alert">
            {errorCode && <strong>[{errorCode}] </strong>}
            {errorMsg}
          </div>
        )}

        {successInfo && (
          <div className="alert alert-success" role="status">
            Queued job <code>{successInfo.job_id.slice(0, 8)}</code> ({successInfo.detection_mode}
            {' '}mode, synthetic GPS, offset {successInfo.gps_time_offset_sec}s).
          </div>
        )}

        <button className="btn btn-primary" type="submit" disabled={submitting}>
          {submitting ? 'Uploading…' : 'Upload & Queue Job'}
        </button>
      </form>
    </section>
  );
}
