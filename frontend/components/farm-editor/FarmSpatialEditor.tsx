'use client';

import { useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Move, Plus, RotateCcw, Save, Sparkles, Trash2, ZoomIn, ZoomOut } from 'lucide-react';
import type { FarmBundle, FieldConfig, SensorConfig, SprinklerConfig, WaterTank } from '@/types/agrinexus';
import { apiFetch } from '@/lib/api';

interface Props {
  bundle: FarmBundle;
  onSaved: (updated: FarmBundle) => void;
}

type DragTarget =
  | { kind: 'field'; id: string; startX: number; startY: number; origX: number; origY: number }
  | { kind: 'resize'; id: string; startX: number; startY: number; origW: number; origL: number }
  | { kind: 'sensor'; id: string }
  | { kind: 'sprinkler'; id: string }
  | { kind: 'tank'; id: string }
  | null;

type Selection =
  | { kind: 'field'; id: string }
  | { kind: 'sensor'; id: string }
  | { kind: 'sprinkler'; id: string }
  | { kind: 'tank'; id: string }
  | null;

function rectsOverlap(a: FieldConfig, b: FieldConfig): boolean {
  return (
    a.x_m < b.x_m + b.width_m - 0.1 &&
    a.x_m + a.width_m > b.x_m + 0.1 &&
    a.y_m < b.y_m + b.length_m - 0.1 &&
    a.y_m + a.length_m > b.y_m + 0.1
  );
}

function snap(v: number): number {
  return Math.round(v * 2) / 2;
}

export function FarmSpatialEditor({ bundle, onSaved }: Props) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [fields, setFields] = useState<FieldConfig[]>(bundle.fields);
  const [sensors, setSensors] = useState<SensorConfig[]>(bundle.sensors);
  const [sprinklers, setSprinklers] = useState<SprinklerConfig[]>(bundle.sprinklers);
  const [tanks, setTanks] = useState<WaterTank[]>(bundle.tanks);

  const [selection, setSelection] = useState<Selection>(
    bundle.fields[0] ? { kind: 'field', id: bundle.fields[0].id } : null
  );
  const [drag, setDrag] = useState<DragTarget>(null);
  const [placeMode, setPlaceMode] = useState<'select' | 'sensor' | 'sprinkler'>('select');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [coverageData, setCoverageData] = useState<Array<Record<string, unknown>> | null>(null);
  const [zoom, setZoom] = useState(1);

  const farmW = bundle.farm.width_m || 120;
  const farmL = bundle.farm.length_m || 90;

  function clientToMetric(clientX: number, clientY: number): { x: number; y: number } {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const ctm = svg.getScreenCTM();
    if (ctm) {
      const pt = svg.createSVGPoint();
      pt.x = clientX;
      pt.y = clientY;
      const transformed = pt.matrixTransform(ctm.inverse());
      return {
        x: snap(Math.max(0, Math.min(farmW, transformed.x))),
        y: snap(Math.max(0, Math.min(farmL, transformed.y))),
      };
    }
    const rect = svg.getBoundingClientRect();
    const x = Math.max(0, Math.min(farmW, ((clientX - rect.left) / rect.width) * farmW));
    const y = Math.max(0, Math.min(farmL, ((clientY - rect.top) / rect.height) * farmL));
    return { x: snap(x), y: snap(y) };
  }

  function updateFieldGeometry(id: string, patch: Partial<FieldConfig>) {
    setFields((prev) =>
      prev.map((f) => {
        if (f.id !== id) return f;
        const next = { ...f, ...patch };
        next.width_m = Math.max(8, next.width_m);
        next.length_m = Math.max(8, next.length_m);
        next.area_m2 = Number((next.width_m * next.length_m).toFixed(2));
        next.boundary_coords = [
          [next.x_m, next.y_m],
          [next.x_m + next.width_m, next.y_m],
          [next.x_m + next.width_m, next.y_m + next.length_m],
          [next.x_m, next.y_m + next.length_m],
        ];
        return next;
      })
    );
  }

  function handlePointerMove(e: React.PointerEvent<SVGSVGElement>) {
    if (!drag) return;
    const pt = clientToMetric(e.clientX, e.clientY);

    if (drag.kind === 'field') {
      const target = fields.find((f) => f.id === drag.id);
      if (!target) return;
      const dxRaw = pt.x - drag.startX;
      const dyRaw = pt.y - drag.startY;
      const newX = snap(Math.max(0, Math.min(farmW - target.width_m, drag.origX + dxRaw)));
      const newY = snap(Math.max(0, Math.min(farmL - target.length_m, drag.origY + dyRaw)));
      const deltaX = newX - target.x_m;
      const deltaY = newY - target.y_m;
      if (deltaX === 0 && deltaY === 0) return;

      updateFieldGeometry(drag.id, { x_m: newX, y_m: newY });
      setSensors((prev) =>
        prev.map((s) =>
          s.field_id === drag.id
            ? { ...s, x_m: snap(s.x_m + deltaX), y_m: snap(s.y_m + deltaY) }
            : s
        )
      );
      setSprinklers((prev) =>
        prev.map((sp) =>
          sp.field_id === drag.id
            ? { ...sp, x_m: snap(sp.x_m + deltaX), y_m: snap(sp.y_m + deltaY) }
            : sp
        )
      );
    } else if (drag.kind === 'resize') {
      const target = fields.find((f) => f.id === drag.id);
      if (!target) return;
      const newW = snap(Math.max(8, Math.min(farmW - target.x_m, drag.origW + (pt.x - drag.startX))));
      const newL = snap(Math.max(8, Math.min(farmL - target.y_m, drag.origL + (pt.y - drag.startY))));
      updateFieldGeometry(drag.id, { width_m: newW, length_m: newL });
    } else if (drag.kind === 'sensor') {
      setSensors((prev) =>
        prev.map((s) => (s.id === drag.id ? { ...s, x_m: pt.x, y_m: pt.y } : s))
      );
    } else if (drag.kind === 'sprinkler') {
      setSprinklers((prev) =>
        prev.map((sp) => (sp.id === drag.id ? { ...sp, x_m: pt.x, y_m: pt.y } : sp))
      );
    } else if (drag.kind === 'tank') {
      setTanks((prev) =>
        prev.map((t) => (t.id === drag.id ? { ...t, x_m: pt.x, y_m: pt.y } : t))
      );
      // Keep tank_level sensor aligned with tank
      setSensors((prev) =>
        prev.map((s) =>
          s.tank_id === drag.id ? { ...s, x_m: pt.x, y_m: pt.y } : s
        )
      );
    }
  }

  function handlePointerUp() {
    if (drag) setDrag(null);
  }

  function handleAddField() {
    const idx = fields.length + 1;
    const newId = crypto.randomUUID();
    const w = 22;
    const l = 22;
    let x = Math.min(farmW - w, 18 + ((idx * 10) % 60));
    let y = Math.min(farmL - l, 10 + ((idx * 12) % 50));
    // Find free spot if occupied
    for (let cy = 6; cy <= farmL - l; cy += 12) {
      let found = false;
      for (let cx = 16; cx <= farmW - w; cx += 12) {
        const probe = { x_m: cx, y_m: cy, width_m: w, length_m: l } as FieldConfig;
        if (!fields.some((f) => rectsOverlap(probe, f))) {
          x = cx;
          y = cy;
          found = true;
          break;
        }
      }
      if (found) break;
    }

    const newField: FieldConfig = {
      id: newId,
      name: `Field ${idx}`,
      x_m: x,
      y_m: y,
      width_m: w,
      length_m: l,
      area_m2: w * l,
      boundary_coords: [
        [x, y],
        [x + w, y],
        [x + w, y + l],
        [x, y + l],
      ],
      crop_type: 'wheat',
      soil_type: 'loam',
      growth_stage: 'mid',
      root_depth_m: 0.8,
      initial_vwc: 0.22,
      target_vwc_min: 0.24,
      target_vwc_max: 0.34,
      field_capacity: 0.34,
      wilting_point: 0.14,
      saturation_point: 0.45,
      operational_status: 'Available',
      water_status: 'Water Required',
    };
    setFields((prev) => [...prev, newField]);
    setSensors((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        field_id: newId,
        name: `SM-${idx}A`,
        sensor_type: 'soil_moisture',
        x_m: x + w * 0.5,
        y_m: y + l * 0.5,
        unit: '% VWC',
        latest_reading: 22.0,
        reliability_score: 100,
        validity_status: 'Valid',
      },
    ]);
    setSprinklers((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        field_id: newId,
        name: `SP-${idx}A`,
        x_m: x + w * 0.5,
        y_m: y + l * 0.5,
        coverage_radius_m: 11,
        flow_rate_l_min: 22,
        efficiency: 0.86,
        operational_status: 'Idle',
      },
    ]);
    setSelection({ kind: 'field', id: newId });
  }

  function handleCanvasClick(e: React.MouseEvent<SVGSVGElement>) {
    if (placeMode === 'select') return;
    const pt = clientToMetric(e.clientX, e.clientY);
    const host = fields.find(
      (f) => pt.x >= f.x_m && pt.x <= f.x_m + f.width_m && pt.y >= f.y_m && pt.y <= f.y_m + f.length_m
    );
    if (!host) {
      setError('Click inside a field boundary to place a field sensor or sprinkler.');
      return;
    }
    setError('');
    if (placeMode === 'sensor') {
      const sid = crypto.randomUUID();
      setSensors((prev) => [
        ...prev,
        {
          id: sid,
          field_id: host.id,
          name: `SM-${prev.length + 1}`,
          sensor_type: 'soil_moisture',
          x_m: pt.x,
          y_m: pt.y,
          unit: '% VWC',
          latest_reading: Number((host.initial_vwc * 100).toFixed(1)),
          reliability_score: 100,
          validity_status: 'Valid',
        },
      ]);
      setSelection({ kind: 'sensor', id: sid });
    } else if (placeMode === 'sprinkler') {
      const spid = crypto.randomUUID();
      setSprinklers((prev) => [
        ...prev,
        {
          id: spid,
          field_id: host.id,
          name: `SP-${prev.length + 1}`,
          x_m: pt.x,
          y_m: pt.y,
          coverage_radius_m: 11,
          flow_rate_l_min: 22,
          efficiency: 0.86,
          operational_status: 'Idle',
        },
      ]);
      setSelection({ kind: 'sprinkler', id: spid });
    }
    setPlaceMode('select');
  }

  async function handleSave() {
    setError('');
    setMessage('');
    setSaving(true);
    try {
      const updated = await apiFetch<FarmBundle>(
        `/api/farms/${bundle.farm.id}/spatial`,
        {
          method: 'PUT',
          body: JSON.stringify({ fields, sensors, sprinklers, tanks }),
        }
      );
      setFields(updated.fields);
      setSensors(updated.sensors);
      setSprinklers(updated.sprinklers);
      setTanks(updated.tanks);
      setMessage('Spatial layout validated & saved.');
      onSaved(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Validation failed');
    } finally {
      setSaving(false);
    }
  }

  async function handleCoverageCheck() {
    setError('');
    try {
      const res = await apiFetch<{ fields: Array<Record<string, unknown>> }>(
        `/api/farms/${bundle.farm.id}/coverage-check`
      );
      setCoverageData(res.fields);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Coverage check failed');
    }
  }

  const overlappingIds = new Set<string>();
  for (let i = 0; i < fields.length; i++) {
    for (let j = i + 1; j < fields.length; j++) {
      if (rectsOverlap(fields[i], fields[j])) {
        overlappingIds.add(fields[i].id);
        overlappingIds.add(fields[j].id);
      }
    }
  }

  const isInsideField = (x: number, y: number, fid: string | null) => {
    if (!fid) return true;
    const f = fields.find((fld) => fld.id === fid);
    if (!f) return false;
    return x >= f.x_m && x <= f.x_m + f.width_m && y >= f.y_m && y <= f.y_m + f.length_m;
  };

  const selectedField = selection?.kind === 'field' ? fields.find((f) => f.id === selection.id) || null : null;
  const selectedSensor = selection?.kind === 'sensor' ? sensors.find((s) => s.id === selection.id) || null : null;
  const selectedSprinkler = selection?.kind === 'sprinkler' ? sprinklers.find((sp) => sp.id === selection.id) || null : null;
  const selectedTank = selection?.kind === 'tank' ? tanks.find((t) => t.id === selection.id) || null : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setPlaceMode('select')}
            className={`flex items-center gap-1 rounded px-3 py-1.5 font-medium border ${
              placeMode === 'select'
                ? 'bg-agri-600 text-white border-agri-600'
                : 'border-[var(--border)] bg-[var(--surface)]'
            }`}
          >
            <Move className="h-3.5 w-3.5" /> Drag / Select
          </button>
          <button
            type="button"
            onClick={() => setPlaceMode('sensor')}
            className={`rounded px-3 py-1.5 font-medium border ${
              placeMode === 'sensor'
                ? 'bg-agri-600 text-white border-agri-600'
                : 'border-[var(--border)] bg-[var(--surface)]'
            }`}
          >
            + Place Soil Sensor
          </button>
          <button
            type="button"
            onClick={() => setPlaceMode('sprinkler')}
            className={`rounded px-3 py-1.5 font-medium border ${
              placeMode === 'sprinkler'
                ? 'bg-agri-600 text-white border-agri-600'
                : 'border-[var(--border)] bg-[var(--surface)]'
            }`}
          >
            + Place Sprinkler
          </button>
          <button
            type="button"
            onClick={handleAddField}
            className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-medium hover:bg-[var(--surface-muted)]"
          >
            <Plus className="h-3.5 w-3.5" /> Add Field
          </button>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            onClick={handleCoverageCheck}
            className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-medium hover:bg-[var(--surface-muted)]"
          >
            <Sparkles className="h-3.5 w-3.5 text-agri-600" /> Coverage Check
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving || overlappingIds.size > 0}
            className="flex items-center gap-1 rounded bg-agri-600 px-3 py-1.5 font-medium text-white hover:bg-agri-700 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" /> {saving ? 'Saving...' : 'Save Layout'}
          </button>
        </div>
      </div>

      {overlappingIds.size > 0 && (
        <div className="flex items-center gap-2 rounded border border-red-400 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs text-red-700 dark:text-red-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>Overlapping fields highlighted in red — drag fields apart before saving.</span>
        </div>
      )}
      {error && (
        <div className="flex items-center gap-2 rounded border border-red-400 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs text-red-700 dark:text-red-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {message && (
        <div className="flex items-center gap-2 rounded border border-agri-500 bg-agri-50 dark:bg-agri-900/30 px-3 py-2 text-xs text-agri-700 dark:text-agri-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{message}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Interactive Draggable 2D Metric Canvas */}
        <div className="lg:col-span-2 panel p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-muted)]">
            <span>
              Interactive 2D Canvas ({farmW}m × {farmL}m, 0.5m snap) — Drag fields, corners, sensors, sprinklers, or tank
            </span>
            <div className="flex items-center gap-2">
              {placeMode !== 'select' && (
                <span className="font-semibold text-agri-600">Click inside a field to place {placeMode}</span>
              )}
              <div className="flex items-center rounded border border-[var(--border)] bg-[var(--surface)] overflow-hidden text-[var(--text)]">
                <button
                  type="button"
                  aria-label="Zoom out 2D canvas"
                  title="Zoom Out"
                  onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.2).toFixed(2))))}
                  className="px-2 py-1 hover:bg-[var(--surface-muted)] border-r border-[var(--border)]"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <span className="px-2 py-0.5 text-[11px] font-medium tabular-nums">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  aria-label="Zoom in 2D canvas"
                  title="Zoom In"
                  onClick={() => setZoom((z) => Math.min(3.0, Number((z + 0.25).toFixed(2))))}
                  className="px-2 py-1 hover:bg-[var(--surface-muted)] border-l border-[var(--border)] border-r"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  aria-label="Reset 2D zoom"
                  title="Reset Zoom"
                  onClick={() => setZoom(1)}
                  className="px-2 py-1 hover:bg-[var(--surface-muted)]"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>
          <div
            className="h-[440px] w-full overflow-auto rounded border border-[var(--border)] bg-[#eef2ea] dark:bg-[#131b14]"
          >
            <svg
              ref={svgRef}
              viewBox={`0 0 ${farmW} ${farmL}`}
              style={{
                width: `${zoom * 100}%`,
                height: `${zoom * 100}%`,
                minWidth: '100%',
                minHeight: '100%',
              }}
              onClick={handleCanvasClick}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerLeave={handlePointerUp}
              className="block select-none touch-none"
            >
            {/* 10m grid lines */}
            {Array.from({ length: Math.floor(farmW / 10) + 1 }).map((_, i) => (
              <line key={`gx-${i}`} x1={i * 10} y1={0} x2={i * 10} y2={farmL} stroke="#94a398" strokeOpacity={0.28} strokeWidth={0.25} />
            ))}
            {Array.from({ length: Math.floor(farmL / 10) + 1 }).map((_, i) => (
              <line key={`gy-${i}`} x1={0} y1={i * 10} x2={farmW} y2={i * 10} stroke="#94a398" strokeOpacity={0.28} strokeWidth={0.25} />
            ))}

            {/* Draggable Fields */}
            {fields.map((f) => {
              const isSelected = selection?.kind === 'field' && selection.id === f.id;
              const isOverlapping = overlappingIds.has(f.id);
              return (
                <g key={f.id}>
                  <rect
                    x={f.x_m}
                    y={f.y_m}
                    width={f.width_m}
                    height={f.length_m}
                    fill={isOverlapping ? '#ef4444' : '#3f7a44'}
                    fillOpacity={isSelected ? 0.34 : 0.2}
                    stroke={isOverlapping ? '#dc2626' : isSelected ? '#22c55e' : '#557859'}
                    strokeWidth={isSelected || isOverlapping ? 0.85 : 0.45}
                    className="cursor-grab active:cursor-grabbing"
                    onPointerDown={(e) => {
                      if (placeMode !== 'select') return;
                      e.stopPropagation();
                      const pt = clientToMetric(e.clientX, e.clientY);
                      setSelection({ kind: 'field', id: f.id });
                      setDrag({ kind: 'field', id: f.id, startX: pt.x, startY: pt.y, origX: f.x_m, origY: f.y_m });
                    }}
                  />
                  <text x={f.x_m + 1.5} y={f.y_m + 3.8} fontSize="2.8" fontWeight="600" fill="currentColor" pointerEvents="none">
                    {f.name}
                  </text>
                  <text x={f.x_m + 1.5} y={f.y_m + 7.0} fontSize="2.1" fill="currentColor" opacity={0.8} pointerEvents="none">
                    {f.crop_type} · {f.width_m}×{f.length_m}m ({f.area_m2} m²)
                  </text>

                  {/* Bottom-right corner resize handle */}
                  {isSelected && (
                    <rect
                      x={f.x_m + f.width_m - 1.8}
                      y={f.y_m + f.length_m - 1.8}
                      width={3.0}
                      height={3.0}
                      rx={0.5}
                      fill="#22c55e"
                      stroke="#ffffff"
                      strokeWidth={0.35}
                      className="cursor-nwse-resize"
                      onPointerDown={(e) => {
                        e.stopPropagation();
                        const pt = clientToMetric(e.clientX, e.clientY);
                        setDrag({ kind: 'resize', id: f.id, startX: pt.x, startY: pt.y, origW: f.width_m, origL: f.length_m });
                      }}
                    />
                  )}
                </g>
              );
            })}

            {/* Draggable Tanks */}
            {tanks.map((t) => {
              const isSelected = selection?.kind === 'tank' && selection.id === t.id;
              return (
                <g
                  key={t.id}
                  className="cursor-grab active:cursor-grabbing"
                  onPointerDown={(e) => {
                    if (placeMode !== 'select') return;
                    e.stopPropagation();
                    setSelection({ kind: 'tank', id: t.id });
                    setDrag({ kind: 'tank', id: t.id });
                  }}
                >
                  <circle
                    cx={t.x_m}
                    cy={t.y_m}
                    r={t.radius_m || 3.5}
                    fill="#2563eb"
                    fillOpacity={0.85}
                    stroke={isSelected ? '#ffffff' : '#93c5fd'}
                    strokeWidth={isSelected ? 0.7 : 0.35}
                  />
                  <text
                    x={t.x_m < 14 ? 1.5 : t.x_m}
                    y={t.y_m - 4.8}
                    fontSize="2.1"
                    textAnchor={t.x_m < 14 ? 'start' : 'middle'}
                    fill="#2563eb"
                    pointerEvents="none"
                  >
                    {t.name}
                  </text>
                </g>
              );
            })}

            {/* Draggable Sprinklers */}
            {sprinklers.map((sp) => {
              const isSelected = selection?.kind === 'sprinkler' && selection.id === sp.id;
              const validPos = isInsideField(sp.x_m, sp.y_m, sp.field_id);
              return (
                <g
                  key={sp.id}
                  className="cursor-grab active:cursor-grabbing"
                  onPointerDown={(e) => {
                    if (placeMode !== 'select') return;
                    e.stopPropagation();
                    setSelection({ kind: 'sprinkler', id: sp.id });
                    setDrag({ kind: 'sprinkler', id: sp.id });
                  }}
                >
                  <circle
                    cx={sp.x_m}
                    cy={sp.y_m}
                    r={sp.coverage_radius_m}
                    fill={validPos ? '#0284c7' : '#ef4444'}
                    fillOpacity={0.12}
                    stroke={validPos ? '#0284c7' : '#ef4444'}
                    strokeDasharray="1.2 1.2"
                    strokeWidth={isSelected ? 0.55 : 0.3}
                  />
                  <circle
                    cx={sp.x_m}
                    cy={sp.y_m}
                    r={1.35}
                    fill={validPos ? '#0ea5e9' : '#ef4444'}
                    stroke="#ffffff"
                    strokeWidth={isSelected ? 0.45 : 0.2}
                  />
                </g>
              );
            })}

            {/* Draggable Sensors */}
            {sensors.map((s) => {
              const isSelected = selection?.kind === 'sensor' && selection.id === s.id;
              const validPos = isInsideField(s.x_m, s.y_m, s.field_id);
              return (
                <g
                  key={s.id}
                  className="cursor-grab active:cursor-grabbing"
                  onPointerDown={(e) => {
                    if (placeMode !== 'select') return;
                    e.stopPropagation();
                    setSelection({ kind: 'sensor', id: s.id });
                    setDrag({ kind: 'sensor', id: s.id });
                  }}
                >
                  <rect
                    x={s.x_m - 1.25}
                    y={s.y_m - 1.25}
                    width={2.5}
                    height={2.5}
                    rx={0.4}
                    fill={!validPos || s.validity_status === 'Invalid' ? '#dc2626' : '#f59e0b'}
                    stroke={isSelected ? '#ffffff' : '#1e293b'}
                    strokeWidth={isSelected ? 0.45 : 0.2}
                  />
                  <text
                    x={s.x_m}
                    y={
                      s.sensor_type === 'water_flow' || s.sensor_type === 'tank_level'
                        ? s.y_m + 3.8
                        : s.y_m - 1.9
                    }
                    fontSize="1.85"
                    textAnchor="middle"
                    fill="currentColor"
                    pointerEvents="none"
                  >
                    {s.name}
                  </text>
                </g>
              );
            })}
          </svg>
          </div>
        </div>

        {/* Context-Aware Entity Inspector */}
        <div className="panel p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between border-b border-[var(--border)] pb-2">
            <span className="font-semibold">
              {selectedField
                ? 'Field Inspector'
                : selectedSensor
                ? 'Sensor Inspector'
                : selectedSprinkler
                ? 'Sprinkler Inspector'
                : selectedTank
                ? 'Tank Inspector'
                : 'Spatial Inspector'}
            </span>
            {selectedField && fields.length > 1 && (
              <button
                type="button"
                onClick={() => {
                  const id = selectedField.id;
                  setFields((p) => p.filter((f) => f.id !== id));
                  setSensors((p) => p.filter((s) => s.field_id !== id));
                  setSprinklers((p) => p.filter((sp) => sp.field_id !== id));
                  setSelection(null);
                }}
                className="flex items-center gap-1 text-red-600 hover:underline"
              >
                <Trash2 className="h-3.5 w-3.5" /> Remove Field
              </button>
            )}
            {selectedSensor && (
              <button
                type="button"
                onClick={() => {
                  setSensors((p) => p.filter((s) => s.id !== selectedSensor.id));
                  setSelection(null);
                }}
                className="flex items-center gap-1 text-red-600 hover:underline"
              >
                <Trash2 className="h-3.5 w-3.5" /> Remove Sensor
              </button>
            )}
            {selectedSprinkler && (
              <button
                type="button"
                onClick={() => {
                  setSprinklers((p) => p.filter((sp) => sp.id !== selectedSprinkler.id));
                  setSelection(null);
                }}
                className="flex items-center gap-1 text-red-600 hover:underline"
              >
                <Trash2 className="h-3.5 w-3.5" /> Remove Sprinkler
              </button>
            )}
          </div>

          {selectedField && (
            <div className="space-y-2.5">
              <div>
                <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Name</label>
                <input
                  value={selectedField.name}
                  onChange={(e) => updateFieldGeometry(selectedField.id, { name: e.target.value })}
                  className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">X (m)</label>
                  <input
                    type="number"
                    step={0.5}
                    value={selectedField.x_m}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { x_m: Number(e.target.value) })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Y (m)</label>
                  <input
                    type="number"
                    step={0.5}
                    value={selectedField.y_m}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { y_m: Number(e.target.value) })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Width (m)</label>
                  <input
                    type="number"
                    min={8}
                    step={0.5}
                    value={selectedField.width_m}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { width_m: Number(e.target.value) })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Length (m)</label>
                  <input
                    type="number"
                    min={8}
                    step={0.5}
                    value={selectedField.length_m}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { length_m: Number(e.target.value) })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Crop</label>
                  <select
                    value={selectedField.crop_type}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { crop_type: e.target.value })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  >
                    <option value="wheat">Wheat</option>
                    <option value="maize">Maize</option>
                    <option value="tomato">Tomato</option>
                    <option value="soybean">Soybean</option>
                    <option value="cotton">Cotton</option>
                    <option value="rice_upland">Upland Rice</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Soil</label>
                  <select
                    value={selectedField.soil_type}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { soil_type: e.target.value })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  >
                    <option value="sandy_loam">Sandy Loam</option>
                    <option value="loam">Loam</option>
                    <option value="clay_loam">Clay Loam</option>
                    <option value="silty_clay">Silty Clay</option>
                    <option value="black_cotton">Black Cotton</option>
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Growth Stage</label>
                  <select
                    value={selectedField.growth_stage}
                    onChange={(e) => updateFieldGeometry(selectedField.id, { growth_stage: e.target.value })}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  >
                    <option value="initial">Initial</option>
                    <option value="development">Development</option>
                    <option value="mid">Mid-Season</option>
                    <option value="late">Late</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Initial VWC (%)</label>
                  <input
                    type="number"
                    step={0.5}
                    min={8}
                    max={48}
                    value={Number((selectedField.initial_vwc * 100).toFixed(1))}
                    onChange={(e) =>
                      updateFieldGeometry(selectedField.id, { initial_vwc: Number(e.target.value) / 100 })
                    }
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
              </div>
              <div className="rounded bg-[var(--surface-muted)] p-2 text-[11px] space-y-1">
                <div>Area: <strong>{selectedField.area_m2} m²</strong></div>
                <div>Sensors: <strong>{sensors.filter((s) => s.field_id === selectedField.id).length}</strong> · Sprinklers: <strong>{sprinklers.filter((sp) => sp.field_id === selectedField.id).length}</strong></div>
              </div>
            </div>
          )}

          {selectedSensor && (
            <div className="space-y-2.5">
              <div>
                <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Name</label>
                <input
                  value={selectedSensor.name}
                  onChange={(e) =>
                    setSensors((p) => p.map((s) => (s.id === selectedSensor.id ? { ...s, name: e.target.value } : s)))
                  }
                  className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">X (m)</label>
                  <input
                    type="number"
                    step={0.5}
                    value={selectedSensor.x_m}
                    onChange={(e) =>
                      setSensors((p) => p.map((s) => (s.id === selectedSensor.id ? { ...s, x_m: Number(e.target.value) } : s)))
                    }
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Y (m)</label>
                  <input
                    type="number"
                    step={0.5}
                    value={selectedSensor.y_m}
                    onChange={(e) =>
                      setSensors((p) => p.map((s) => (s.id === selectedSensor.id ? { ...s, y_m: Number(e.target.value) } : s)))
                    }
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
              </div>
              <div className="text-[var(--text-muted)]">Type: <strong>{selectedSensor.sensor_type}</strong></div>
              {!isInsideField(selectedSensor.x_m, selectedSensor.y_m, selectedSensor.field_id) && (
                <div className="text-red-500 font-medium">Sensor must stay inside its assigned field!</div>
              )}
            </div>
          )}

          {selectedSprinkler && (
            <div className="space-y-2.5">
              <div>
                <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Name</label>
                <input
                  value={selectedSprinkler.name}
                  onChange={(e) =>
                    setSprinklers((p) => p.map((sp) => (sp.id === selectedSprinkler.id ? { ...sp, name: e.target.value } : sp)))
                  }
                  className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Radius (m)</label>
                  <input
                    type="number"
                    min={3}
                    max={30}
                    step={0.5}
                    value={selectedSprinkler.coverage_radius_m}
                    onChange={(e) =>
                      setSprinklers((p) =>
                        p.map((sp) =>
                          sp.id === selectedSprinkler.id ? { ...sp, coverage_radius_m: Number(e.target.value) } : sp
                        )
                      )
                    }
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">Flow (L/min)</label>
                  <input
                    type="number"
                    min={5}
                    max={100}
                    value={selectedSprinkler.flow_rate_l_min}
                    onChange={(e) =>
                      setSprinklers((p) =>
                        p.map((sp) =>
                          sp.id === selectedSprinkler.id ? { ...sp, flow_rate_l_min: Number(e.target.value) } : sp
                        )
                      )
                    }
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
                  />
                </div>
              </div>
              {!isInsideField(selectedSprinkler.x_m, selectedSprinkler.y_m, selectedSprinkler.field_id) && (
                <div className="text-red-500 font-medium">Sprinkler must stay inside its assigned field!</div>
              )}
            </div>
          )}

          {selectedTank && (
            <div className="space-y-2">
              <div className="font-medium">{selectedTank.name}</div>
              <div>Position: ({selectedTank.x_m}m, {selectedTank.y_m}m)</div>
              <div>Capacity: {selectedTank.capacity_liters} L</div>
            </div>
          )}

          {!selection && (
            <div className="text-[var(--text-muted)]">
              Drag any field, corner resize handle, sensor, sprinkler, or water tank directly on the 2D canvas.
            </div>
          )}
        </div>
      </div>

      {coverageData && (
        <div className="panel p-4 space-y-2">
          <h3 className="text-xs font-semibold">Geometry-Based Coverage &amp; Placement Advisor</h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {coverageData.map((row) => {
              const cov = row.sprinkler_coverage as Record<string, unknown>;
              const adv = row.sensor_advisor as { warnings: string[] };
              return (
                <div key={String(row.field_id)} className="panel-muted p-3 space-y-1">
                  <div className="font-semibold">{String(row.field_name)}</div>
                  <div>Unique Coverage: <strong>{String(cov.coverage_pct)}%</strong> ({String(cov.unique_covered_area_m2)} / {String(cov.field_area_m2)} m²)</div>
                  <div>Overlap Area: {String(cov.overlap_area_m2)} m² · Flow: {String(cov.active_flow_l_min)} L/min</div>
                  {adv.warnings.length > 0 && (
                    <div className="text-amber-700 dark:text-amber-300">{adv.warnings.join(' ')}</div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
