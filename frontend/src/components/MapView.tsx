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

const DEFAULT_CENTER: [number, number] = [35.681236, 139.767125];
const DEFAULT_ZOOM = 15;

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function createTeardropPin(task: CleanupTask, isSelected: boolean): L.DivIcon {
  const color = TASK_STATUS_COLORS[task.status] ?? '#0284c7';
  const scale = isSelected ? 1.2 : 1;
  const width = Math.round(28 * scale);
  const height = Math.round(38 * scale);
  const stroke = task.is_mock ? '#0f172a' : '#ffffff';
  const dash = task.is_mock ? 'stroke-dasharray="3 2"' : '';

  const svg = `
    <svg width="${width}" height="${height}" viewBox="0 0 28 38" fill="none" xmlns="http://www.w3.org/2000/svg"
         style="filter: drop-shadow(0 3px 5px rgba(15, 23, 42, 0.35));">
      <path d="M14 1C6.82 1 1 6.82 1 14c0 9.75 13 22.5 13 22.5S27 23.75 27 14C27 6.82 21.18 1 14 1z"
            fill="${color}" stroke="${stroke}" stroke-width="2" ${dash}/>
      <circle cx="14" cy="14" r="5" fill="#ffffff"/>
    </svg>
  `;

  return L.divIcon({
    className: 'teardrop-marker',
    html: svg,
    iconSize: [width, height],
    iconAnchor: [width / 2, height],
    popupAnchor: [0, -height + 4],
  });
}

function buildCalloutPopup(
  task: CleanupTask,
  onSelectTask: (task: CleanupTask) => void,
): HTMLElement {
  const container = document.createElement('div');
  container.className = 'callout-popup';

  const headerColor = TASK_STATUS_COLORS[task.status] ?? '#0f766e';
  const modeLabel = task.is_mock ? 'MOCK' : 'REAL';

  container.innerHTML = `
    <div class="callout-header" style="background:${headerColor}">
      <span>${escapeHtml(formatWasteClass(task.primary_class))}</span>
      <span class="callout-status">${escapeHtml(formatTaskStatus(task.status))}</span>
    </div>
    <div class="callout-body">
      <div class="callout-coords">${task.latitude.toFixed(5)}, ${task.longitude.toFixed(5)}</div>
      <div class="callout-time">${escapeHtml(formatUtc(task.last_seen_utc))}</div>
      <div class="callout-badges">
        <span class="mini-tag mini-synthetic">Synthetic GPS</span>
        <span class="mini-tag ${task.is_mock ? 'mini-mock' : 'mini-real'}">${modeLabel}</span>
        <span class="mini-tag mini-count">×${task.detection_count}</span>
      </div>
    </div>
  `;

  container.addEventListener('click', () => {
    onSelectTask(task);
  });

  return container;
}

export function MapView({ tasks, selectedTaskId, onSelectTask }: MapViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const markerByIdRef = useRef<Map<string, L.Marker>>(new Map());
  const hasFittedRef = useRef(false);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      zoomControl: false,
    });

    L.control.zoom({ position: 'bottomright' }).addTo(map);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map);

    const layer = L.layerGroup().addTo(map);
    mapRef.current = map;
    markersLayerRef.current = layer;

    // Ensure proper Leaflet sizing inside flex layout
    const timer = window.setTimeout(() => map.invalidateSize(), 120);

    return () => {
      window.clearTimeout(timer);
      map.remove();
      mapRef.current = null;
      markersLayerRef.current = null;
      markerByIdRef.current.clear();
      hasFittedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layer = markersLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    markerByIdRef.current.clear();

    if (tasks.length === 0) {
      hasFittedRef.current = false;
      return;
    }

    const latLngs: L.LatLngExpression[] = [];

    for (const task of tasks) {
      const latLng: L.LatLngExpression = [task.latitude, task.longitude];
      latLngs.push(latLng);

      const marker = L.marker(latLng, {
        icon: createTeardropPin(task, task.id === selectedTaskId),
        zIndexOffset: task.id === selectedTaskId ? 1000 : 0,
        title: `${formatWasteClass(task.primary_class)} (${task.status}, Synthetic GPS, ${
          task.is_mock ? 'MOCK' : 'REAL'
        })`,
      });

      marker.bindPopup(() => buildCalloutPopup(task, onSelectTask), {
        className: 'custom-callout-popup',
        closeButton: false,
      });

      marker.on('click', () => {
        onSelectTask(task);
      });

      marker.addTo(layer);
      markerByIdRef.current.set(task.id, marker);
    }

    if (!hasFittedRef.current && latLngs.length > 0) {
      if (latLngs.length === 1) {
        map.setView(latLngs[0], 16);
      } else {
        const bounds = L.latLngBounds(latLngs);
        map.fitBounds(bounds, { padding: [56, 56], maxZoom: 17 });
      }
      hasFittedRef.current = true;
    }
  }, [tasks, selectedTaskId, onSelectTask]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedTaskId) return;
    const marker = markerByIdRef.current.get(selectedTaskId);
    if (marker) {
      const pos = marker.getLatLng();
      map.panTo(pos, { animate: true, duration: 0.45 });
      marker.openPopup();
    }
  }, [selectedTaskId]);

  return (
    <div className="map-fill-wrap">
      <div
        ref={containerRef}
        className="map-fill-canvas"
        role="region"
        aria-label="Cleanup tasks map (synthetic GPS coordinates)"
      />
      <div className="map-floating-legend" aria-label="Map marker legend">
        {(['OPEN', 'IN_PROGRESS', 'RESOLVED', 'DISMISSED'] as const).map((status) => (
          <span key={status} className="legend-item">
            <span
              className="legend-dot"
              style={{ backgroundColor: TASK_STATUS_COLORS[status] }}
            />
            {formatTaskStatus(status)}
          </span>
        ))}
        <span className="legend-sep">|</span>
        <span className="legend-item">Dashed = Mock</span>
      </div>
    </div>
  );
}
