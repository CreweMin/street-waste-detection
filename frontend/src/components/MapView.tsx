import { useEffect, useRef } from 'react';
import L from 'leaflet';
import type { CleanupTask } from '../types/api';
import {
  TASK_STATUS_COLORS,
  formatTaskStatus,
  formatUtc,
  formatWasteClass,
} from './Badges';

interface MapViewProps {
  tasks: CleanupTask[];
  selectedTaskId: string | null;
  onSelectTask: (task: CleanupTask) => void;
}

const DEFAULT_CENTER: [number, number] = [37.7749, -122.4194];
const DEFAULT_ZOOM = 13;

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function createTaskIcon(task: CleanupTask, isSelected: boolean): L.DivIcon {
  const color = TASK_STATUS_COLORS[task.status] ?? '#334155';
  const size = isSelected ? 24 : 18;
  const ring = isSelected ? '0 0 0 4px rgba(15, 23, 42, 0.25)' : '0 2px 6px rgba(15, 23, 42, 0.35)';
  const mockDash = task.is_mock ? 'dashed' : 'solid';

  return L.divIcon({
    className: 'task-marker-wrapper',
    html: `<span style="
      display:block;
      width:${size}px;
      height:${size}px;
      border-radius:9999px;
      background:${color};
      border:2px ${mockDash} #ffffff;
      box-shadow:${ring};
    "></span>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    popupAnchor: [0, -size / 2],
  });
}

function buildPopupElement(task: CleanupTask, onSelectTask: (task: CleanupTask) => void): HTMLElement {
  const container = document.createElement('div');
  container.className = 'map-popup';

  const modeBadgeClass = task.is_mock ? 'badge-mock' : 'badge-real';
  const modeLabel = task.is_mock ? 'MOCK MODE' : 'REAL MODE';

  container.innerHTML = `
    <div class="map-popup-title">${escapeHtml(formatWasteClass(task.primary_class))}</div>
    <div class="map-popup-badges">
      <span class="badge badge-task-${task.status.toLowerCase()}">${escapeHtml(formatTaskStatus(task.status))}</span>
      <span class="badge badge-synthetic">SYNTHETIC GPS</span>
      <span class="badge ${modeBadgeClass}">${modeLabel}</span>
    </div>
    <div class="map-popup-meta">
      <div>Coords: <code>${task.latitude.toFixed(6)}, ${task.longitude.toFixed(6)}</code></div>
      <div>Detections: <strong>${task.detection_count}</strong></div>
      <div>Last seen: ${escapeHtml(formatUtc(task.last_seen_utc))}</div>
    </div>
  `;

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn btn-primary btn-sm map-popup-btn';
  button.textContent = 'View Details';
  button.addEventListener('click', () => {
    onSelectTask(task);
  });
  container.appendChild(button);

  return container;
}

export function MapView({ tasks, selectedTaskId, onSelectTask }: MapViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const hasFittedRef = useRef(false);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map);

    const layer = L.layerGroup().addTo(map);
    mapRef.current = map;
    markersLayerRef.current = layer;

    return () => {
      map.remove();
      mapRef.current = null;
      markersLayerRef.current = null;
      hasFittedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layer = markersLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();

    if (tasks.length === 0) {
      hasFittedRef.current = false;
      return;
    }

    const latLngs: L.LatLngExpression[] = [];

    for (const task of tasks) {
      const latLng: L.LatLngExpression = [task.latitude, task.longitude];
      latLngs.push(latLng);

      const marker = L.marker(latLng, {
        icon: createTaskIcon(task, task.id === selectedTaskId),
        title: `${formatWasteClass(task.primary_class)} (${task.status}, Synthetic GPS, ${
          task.is_mock ? 'MOCK' : 'REAL'
        })`,
      });

      marker.bindPopup(() => buildPopupElement(task, onSelectTask));
      marker.on('click', () => {
        onSelectTask(task);
      });

      marker.addTo(layer);
    }

    if (!hasFittedRef.current && latLngs.length > 0) {
      if (latLngs.length === 1) {
        map.setView(latLngs[0], 16);
      } else {
        const bounds = L.latLngBounds(latLngs);
        map.fitBounds(bounds, { padding: [40, 40], maxZoom: 17 });
      }
      hasFittedRef.current = true;
    }
  }, [tasks, selectedTaskId, onSelectTask]);

  return (
    <div className="map-container-wrap">
      <div
        ref={containerRef}
        className="map-canvas"
        role="region"
        aria-label="Cleanup tasks map (synthetic GPS coordinates)"
      />
      <div className="map-overlay-legend" aria-label="Map marker legend">
        <span className="legend-title">Marker Status</span>
        {(['OPEN', 'IN_PROGRESS', 'RESOLVED', 'DISMISSED'] as const).map((status) => (
          <span key={status} className="legend-item">
            <span
              className="legend-dot"
              style={{ backgroundColor: TASK_STATUS_COLORS[status] }}
            />
            {formatTaskStatus(status)}
          </span>
        ))}
        <span className="legend-divider" />
        <span className="legend-note">
          Dashed ring = <strong>Mock</strong> · All pins = <strong>Synthetic GPS</strong>
        </span>
      </div>
    </div>
  );
}
