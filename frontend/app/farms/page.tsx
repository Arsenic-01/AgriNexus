'use client';

import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Dices, Layers, PlusCircle, Trash2 } from 'lucide-react';
import { FarmSpatialEditor } from '@/components/farm-editor/FarmSpatialEditor';
import { apiFetch } from '@/lib/api';
import type { Farm, FarmBundle } from '@/types/agrinexus';

export default function FarmsPage() {
  const qc = useQueryClient();
  const [selectedFarmId, setSelectedFarmId] = useState<string | null>(null);
  const [seedInput, setSeedInput] = useState(2026);
  const [randomFieldCount, setRandomFieldCount] = useState(5);
  const [customName, setCustomName] = useState('');
  const [busy, setBusy] = useState(false);

  const { data: farms = [], isLoading } = useQuery({
    queryKey: ['farms'],
    queryFn: () => apiFetch<Farm[]>('/api/farms'),
  });

  const activeId = selectedFarmId || farms[0]?.id || null;

  const { data: bundle } = useQuery({
    queryKey: ['farm-bundle', activeId],
    queryFn: () => apiFetch<FarmBundle>(`/api/farms/${activeId}`),
    enabled: Boolean(activeId),
  });

  async function handleCreateSample() {
    setBusy(true);
    try {
      const created = await apiFetch<FarmBundle>('/api/farms/sample', { method: 'POST' });
      await qc.invalidateQueries({ queryKey: ['farms'] });
      setSelectedFarmId(created.farm.id);
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateRandom() {
    setBusy(true);
    try {
      const created = await apiFetch<FarmBundle>('/api/farms/random', {
        method: 'POST',
        body: JSON.stringify({ seed: seedInput, num_fields: randomFieldCount }),
      });
      await qc.invalidateQueries({ queryKey: ['farms'] });
      setSelectedFarmId(created.farm.id);
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateCustom(e: React.FormEvent) {
    e.preventDefault();
    if (!customName.trim()) return;
    setBusy(true);
    try {
      const created = await apiFetch<FarmBundle>('/api/farms', {
        method: 'POST',
        body: JSON.stringify({ name: customName.trim(), width_m: 120, length_m: 90 }),
      });
      setCustomName('');
      await qc.invalidateQueries({ queryKey: ['farms'] });
      setSelectedFarmId(created.farm.id);
    } finally {
      setBusy(false);
    }
  }

  async function handleArchiveFarm(id: string) {
    await apiFetch(`/api/farms/${id}`, { method: 'DELETE' });
    await qc.invalidateQueries({ queryKey: ['farms'] });
    if (activeId === id) setSelectedFarmId(null);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Farms &amp; 2D Spatial Editor</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Configure virtual farms, field polygons, sensor placements, and sprinkler geometry
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            disabled={busy}
            onClick={handleCreateSample}
            className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-medium hover:bg-[var(--surface-muted)]"
          >
            <Layers className="h-3.5 w-3.5 text-agri-600" /> + Sample Farm
          </button>

          <div className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-1">
            <span className="text-[var(--text-muted)]">Seed</span>
            <input
              type="number"
              value={seedInput}
              onChange={(e) => setSeedInput(Number(e.target.value))}
              className="w-16 rounded border border-[var(--border)] bg-[var(--bg)] px-1.5 py-0.5 text-xs"
            />
            <span className="text-[var(--text-muted)]">Fields</span>
            <input
              type="number"
              min={2}
              max={12}
              value={randomFieldCount}
              onChange={(e) => setRandomFieldCount(Number(e.target.value))}
              className="w-12 rounded border border-[var(--border)] bg-[var(--bg)] px-1.5 py-0.5 text-xs"
            />
            <button
              type="button"
              disabled={busy}
              onClick={handleCreateRandom}
              className="flex items-center gap-1 rounded bg-agri-600 px-2.5 py-1 text-white hover:bg-agri-700"
            >
              <Dices className="h-3.5 w-3.5" /> Generate
            </button>
          </div>

          <form onSubmit={handleCreateCustom} className="flex items-center gap-1">
            <input
              type="text"
              placeholder="Custom farm name..."
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              className="rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-xs"
            />
            <button
              type="submit"
              disabled={busy}
              className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 font-medium hover:bg-[var(--surface-muted)]"
            >
              <PlusCircle className="h-3.5 w-3.5" /> Create
            </button>
          </form>
        </div>
      </div>

      {/* Farm Selector Strip */}
      <div className="flex flex-wrap gap-2">
        {isLoading && <span className="text-xs text-[var(--text-muted)]">Loading farms...</span>}
        {farms.map((fm) => (
          <div
            key={fm.id}
            className={`flex items-center gap-2 rounded border px-3 py-2 text-left text-xs transition-colors ${
              fm.id === activeId
                ? 'border-agri-600 bg-agri-50 dark:bg-agri-900/30'
                : 'border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-muted)]'
            }`}
          >
            <button type="button" onClick={() => setSelectedFarmId(fm.id)} className="text-left">
              <div className="font-semibold">{fm.name}</div>
              <div className="text-[11px] text-[var(--text-muted)]">
                {fm.field_count ?? '-'} fields · {fm.total_area_m2} m² · {fm.source_type}
              </div>
            </button>
            {farms.length > 1 && (
              <button
                type="button"
                title="Archive farm"
                onClick={() => handleArchiveFarm(fm.id)}
                className="rounded p-1 text-[var(--text-muted)] hover:text-red-500"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        ))}
      </div>

      {bundle && (
        <FarmSpatialEditor
          key={bundle.farm.id}
          bundle={bundle}
          onSaved={() => {
            qc.invalidateQueries({ queryKey: ['farms'] });
            qc.invalidateQueries({ queryKey: ['farm-bundle', bundle.farm.id] });
          }}
        />
      )}
    </div>
  );
}
