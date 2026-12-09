'use client';

import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Dices, Layers, PlusCircle, Trash2 } from 'lucide-react';
import { FarmSpatialEditor } from '@/components/farm-editor/FarmSpatialEditor';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { apiFetch } from '@/lib/api';
import type { Farm, FarmBundle } from '@/types/agrinexus';

export default function FarmsPage() {
  const qc = useQueryClient();
  const [selectedFarmId, setSelectedFarmId] = useState<string | null>(() =>
    typeof window !== 'undefined' ? new URLSearchParams(window.location.search).get('id') : null
  );
  const [seedInput, setSeedInput] = useState(2026);
  const [randomFieldCount, setRandomFieldCount] = useState(5);
  const [customName, setCustomName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  const { data: farms = [], isLoading } = useQuery({
    queryKey: ['farms'],
    queryFn: () => apiFetch<Farm[]>('/api/farms'),
  });

  const activeId = (selectedFarmId && farms.some((f) => f.id === selectedFarmId) ? selectedFarmId : farms[0]?.id) || null;

  const { data: bundle } = useQuery({
    queryKey: ['farm-bundle', activeId],
    queryFn: () => apiFetch<FarmBundle>(`/api/farms/${activeId}`),
    enabled: Boolean(activeId),
  });

  async function handleCreateSample() {
    setError('');
    setFeedback('');
    setBusy(true);
    try {
      const created = await apiFetch<FarmBundle>('/api/farms/sample', { method: 'POST' });
      await qc.invalidateQueries({ queryKey: ['farms'] });
      setSelectedFarmId(created.farm.id);
      setFeedback(`Added sample estate "${created.farm.name}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create sample farm');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateRandom() {
    setError('');
    setFeedback('');
    setBusy(true);
    try {
      const created = await apiFetch<FarmBundle>('/api/farms/random', {
        method: 'POST',
        body: JSON.stringify({ seed: seedInput, num_fields: randomFieldCount }),
      });
      await qc.invalidateQueries({ queryKey: ['farms'] });
      setSelectedFarmId(created.farm.id);
      setFeedback(`Generated farm "${created.farm.name}" (seed ${seedInput}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate random farm');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateCustom(e: React.FormEvent) {
    e.preventDefault();
    if (!customName.trim()) return;
    setError('');
    setFeedback('');
    setBusy(true);
    try {
      const created = await apiFetch<FarmBundle>('/api/farms', {
        method: 'POST',
        body: JSON.stringify({ name: customName.trim(), width_m: 120, length_m: 90 }),
      });
      setCustomName('');
      await qc.invalidateQueries({ queryKey: ['farms'] });
      setSelectedFarmId(created.farm.id);
      setFeedback(`Created custom farm "${created.farm.name}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create custom farm');
    } finally {
      setBusy(false);
    }
  }

  async function handleArchiveFarm(fm: Farm) {
    if (!window.confirm(`Archive farm "${fm.name}"? Existing simulation snapshots remain intact.`)) {
      return;
    }
    setError('');
    setFeedback('');
    setBusy(true);
    try {
      await apiFetch(`/api/farms/${fm.id}`, { method: 'DELETE' });
      await qc.invalidateQueries({ queryKey: ['farms'] });
      if (activeId === fm.id) setSelectedFarmId(null);
      setFeedback(`Archived "${fm.name}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to archive farm');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Farms &amp; 2D Spatial Editor</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Select a virtual estate or create one below, then drag fields, sensors, sprinklers, and reservoirs on the metric grid
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            disabled={busy}
            onClick={handleCreateSample}
            className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-medium hover:bg-[var(--surface-muted)] disabled:opacity-50"
          >
            <Layers className="h-3.5 w-3.5 text-agri-600" /> + Sample Farm
          </button>

          <div className="flex flex-wrap items-center gap-1.5 rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-1">
            <label className="text-[var(--text-muted)]" htmlFor="farm-seed">Seed</label>
            <input
              id="farm-seed"
              type="number"
              value={seedInput}
              onChange={(e) => setSeedInput(Number(e.target.value))}
              className="w-16 rounded border border-[var(--border)] bg-[var(--bg)] px-1.5 py-0.5 text-xs"
            />
            <label className="text-[var(--text-muted)]" htmlFor="farm-fields">Fields</label>
            <input
              id="farm-fields"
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
              className="flex items-center gap-1 rounded bg-agri-600 px-2.5 py-1 text-white hover:bg-agri-700 disabled:opacity-50"
            >
              <Dices className="h-3.5 w-3.5" /> Generate
            </button>
          </div>

          <form onSubmit={handleCreateCustom} className="flex items-center gap-1">
            <input
              type="text"
              placeholder="Custom farm name..."
              aria-label="Custom farm name"
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              className="rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-xs"
            />
            <button
              type="submit"
              disabled={busy || !customName.trim()}
              className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 font-medium hover:bg-[var(--surface-muted)] disabled:opacity-50"
            >
              <PlusCircle className="h-3.5 w-3.5" /> Create
            </button>
          </form>
        </div>
      </div>

      {error && <AlertBanner variant="error">{error}</AlertBanner>}
      {feedback && <AlertBanner variant="success">{feedback}</AlertBanner>}

      {/* Farm Selector Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
        {isLoading && <span className="text-xs text-[var(--text-muted)]">Loading farms...</span>}
        {farms.map((fm) => (
          <div
            key={fm.id}
            className={`flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs transition-colors ${
              fm.id === activeId
                ? 'border-agri-600 bg-agri-50 dark:bg-agri-900/30'
                : 'border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-muted)]'
            }`}
          >
            <button
              type="button"
              onClick={() => setSelectedFarmId(fm.id)}
              className="text-left min-w-0 flex-1"
            >
              <div className="font-semibold truncate">{fm.name}</div>
              <div className="text-[11px] text-[var(--text-muted)]">
                {fm.field_count ?? '-'} fields · {fm.total_area_m2} m² · {fm.source_type}
              </div>
            </button>
            {farms.length > 1 && (
              <button
                type="button"
                aria-label={`Archive ${fm.name}`}
                title="Archive farm"
                disabled={busy}
                onClick={() => handleArchiveFarm(fm)}
                className="shrink-0 rounded p-1 text-[var(--text-muted)] hover:text-red-500 disabled:opacity-50"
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
