'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Check,
  CloudRain,
  Download,
  FastForward,
  Pause,
  Pencil,
  Play,
  PlusCircle,
  Square,
  StepForward,
  Trash2,
  X,
  Zap,
} from 'lucide-react';
import { BrandLogo } from '@/components/BrandLogo';
import { FarmTwin3D } from '@/components/digital-twin/FarmTwin3D';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import { API_BASE_URL, apiFetch, getJobStreamUrl } from '@/lib/api';
import { formatAlgorithm, formatCrop, formatSoil } from '@/lib/formatters';
import { useAuthStore } from '@/stores/authStore';
import type { LiveSimulationState, SimulationJob } from '@/types/agrinexus';

interface JobResultsPayload {
  summary: Record<string, unknown>;
  field_summaries: Array<{
    field_id: string;
    field_name: string;
    crop_type: string;
    soil_type: string;
    area_m2: number;
    unique_covered_area_m2: number;
    coverage_pct: number;
    irrigation_events: number;
    water_consumed_l: number;
    unmet_demand_l: number;
    sensor_faults: number;
    final_true_vwc: number;
    target_compliance_pct: number;
    critical_duration_min: number;
  }>;
  metrics: {
    classification: Record<string, number>;
    expected_range: Record<string, number>;
    irrigation: Record<string, number>;
    ledger_reconciliation: Record<string, unknown>;
  };
  plots: Record<string, string>;
}

export default function JobDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const setActiveJobId = useAuthStore((s) => s.setActiveJobId);
  const token = useAuthStore((s) => s.token);

  const [streamLive, setStreamLive] = useState<LiveSimulationState | null>(null);
  const [speed, setSpeed] = useState(8);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const [renaming, setRenaming] = useState(false);
  const [renameValue, setRenameValue] = useState('');

  useEffect(() => {
    if (id) setActiveJobId(id);
  }, [id, setActiveJobId]);

  const { data: job, refetch: refetchJob } = useQuery({
    queryKey: ['job', id],
    queryFn: () => apiFetch<SimulationJob>(`/api/jobs/${id}`),
  });

  const { data: initialLive } = useQuery({
    queryKey: ['job-live', id],
    queryFn: () => apiFetch<LiveSimulationState>(`/api/jobs/${id}/live`),
  });

  const live = streamLive ?? initialLive ?? null;

  const isCompleted = (live?.status || job?.status) === 'Completed';

  const { data: results, refetch: refetchResults } = useQuery({
    queryKey: ['job-results', id],
    queryFn: () => apiFetch<JobResultsPayload>(`/api/jobs/${id}/results`),
    enabled: isCompleted,
  });

  // Subscribe to SSE live events
  useEffect(() => {
    if (!id || !token) return;
    const es = new EventSource(getJobStreamUrl(id));
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.state) setStreamLive(msg.state);
        if (msg.type === 'completed' || msg.type === 'status' || msg.type === 'failed') {
          refetchJob();
          if (msg.type === 'completed') {
            refetchResults();
            qc.invalidateQueries({ queryKey: ['jobs'] });
          }
        }
      } catch {
        // ignore heartbeat parse
      }
    };
    return () => es.close();
  }, [id, token, refetchJob, refetchResults, qc]);

  async function action(path: string, method = 'POST', body?: unknown) {
    setActionError('');
    setBusy(true);
    try {
      const res = await apiFetch<LiveSimulationState>(`/api/jobs/${id}${path}`, {
        method,
        body: body ? JSON.stringify(body) : undefined,
      });
      if (res && res.fields) setStreamLive(res);
      await refetchJob();
      if (path.includes('fast_mode=true')) await refetchResults();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Job action failed');
    } finally {
      setBusy(false);
    }
  }

  function downloadFile(kind: 'csv' | 'json') {
    const url = `${API_BASE_URL}/api/jobs/${id}/export/${kind}`;
    fetch(url, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => r.blob())
      .then((blob) => {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `agrinexus_${id.slice(0, 8)}.${kind}`;
        a.click();
      });
  }

  const status = live?.status || job?.status || 'Draft';

  async function saveRename() {
    const trimmed = renameValue.trim();
    if (trimmed.length < 2) return;
    setBusy(true);
    try {
      await apiFetch(`/api/jobs/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ name: trimmed }),
      });
      setRenaming(false);
      await qc.invalidateQueries({ queryKey: ['job', id] });
      await qc.invalidateQueries({ queryKey: ['jobs'] });
    } finally {
      setBusy(false);
    }
  }

  async function deleteCurrentJob() {
    if (!window.confirm(`Delete simulation job "${job?.name || id}"?`)) return;
    setBusy(true);
    try {
      await apiFetch(`/api/jobs/${id}`, { method: 'DELETE' });
      setActiveJobId(null);
      await qc.invalidateQueries({ queryKey: ['jobs'] });
      router.push('/jobs');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      {/* Header & Execution Controls */}
      {actionError && <AlertBanner variant="error">{actionError}</AlertBanner>}
      <div className="panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            {renaming ? (
              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={renameValue}
                  onChange={(e) => setRenameValue(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') saveRename();
                    if (e.key === 'Escape') setRenaming(false);
                  }}
                  className="rounded border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-sm font-semibold"
                  autoFocus
                />
                <button
                  type="button"
                  disabled={busy}
                  onClick={saveRename}
                  title="Save job name"
                  className="rounded bg-agri-600 p-1 text-white hover:bg-agri-700"
                >
                  <Check className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setRenaming(false)}
                  title="Cancel"
                  className="rounded border border-[var(--border)] p-1 hover:bg-[var(--surface-muted)]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <>
                <h1 className="text-lg font-semibold">{job?.name || 'Simulation Job'}</h1>
                {job && (
                  <button
                    type="button"
                    onClick={() => {
                      setRenameValue(job.name);
                      setRenaming(true);
                    }}
                    title="Rename job"
                    className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--text)]"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                )}
              </>
            )}
            <StatusBadge status={status} />
            <StatusBadge status={live?.research_outcome || job?.research_outcome || 'Not Evaluated'} />
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            Sim Time: <strong>{live?.current_sim_time?.slice(0, 19).replace('T', ' ')}</strong> · Tick{' '}
            <strong>{live?.current_tick ?? 0}</strong> / {live?.total_ticks ?? job?.total_ticks ?? 0} (
            {live?.progress_pct ?? 0}%) · Strategy: <strong>{job?.algorithm ? formatAlgorithm(job.algorithm) : '—'}</strong>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {status !== 'Completed' && status !== 'Cancelled' && (
            <>
              <button
                type="button"
                disabled={busy || status === 'Running'}
                onClick={() => action('/start')}
                className="flex items-center gap-1 rounded bg-agri-600 px-3 py-1.5 font-medium text-white hover:bg-agri-700 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" /> {status === 'Paused' ? 'Resume' : 'Start'}
              </button>
              <button
                type="button"
                disabled={busy || status === 'Running'}
                onClick={() => action('/start?fast_mode=true')}
                className="flex items-center gap-1 rounded border border-agri-600 px-3 py-1.5 font-medium text-agri-600 hover:bg-agri-50 disabled:opacity-50"
              >
                <FastForward className="h-3.5 w-3.5" /> Fast Complete
              </button>
              <button
                type="button"
                disabled={busy || status !== 'Running'}
                onClick={() => action('/pause')}
                className="flex items-center gap-1 rounded border border-[var(--border)] px-2.5 py-1.5 hover:bg-[var(--surface-muted)] disabled:opacity-50"
              >
                <Pause className="h-3.5 w-3.5" /> Pause
              </button>
              <button
                type="button"
                disabled={busy || status === 'Running'}
                onClick={() => action('/step?steps=12')}
                className="flex items-center gap-1 rounded border border-[var(--border)] px-2.5 py-1.5 hover:bg-[var(--surface-muted)] disabled:opacity-50"
              >
                <StepForward className="h-3.5 w-3.5" /> +1h Step
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => action('/cancel')}
                className="flex items-center gap-1 rounded border border-red-400 px-2.5 py-1.5 text-red-600 hover:bg-red-50"
              >
                <Square className="h-3.5 w-3.5" /> Cancel
              </button>
              <select
                value={speed}
                onChange={(e) => {
                  const s = Number(e.target.value);
                  setSpeed(s);
                  action('/speed', 'POST', { sim_speed: s });
                }}
                className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5"
              >
                <option value={2}>2x Speed</option>
                <option value={8}>8x Speed</option>
                <option value={24}>24x Speed</option>
                <option value={60}>60x Speed</option>
              </select>
            </>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={deleteCurrentJob}
            title="Delete simulation job"
            className="flex items-center gap-1 rounded border border-red-400/70 px-2.5 py-1.5 text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" /> Delete
          </button>
        </div>
      </div>

      {/* Live Injection Controls */}
      {live && status !== 'Completed' && status !== 'Cancelled' && (
        <div className="panel p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-medium text-[var(--text-muted)]">Live Scenario Triggers:</span>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() =>
                action('/events/rainfall', 'POST', {
                  rainfall_mm_per_hour: 22,
                  field_ids: live.fields[0] ? [live.fields[0].id] : [],
                  start_tick: live.current_tick,
                  end_tick: live.current_tick + 12,
                  unexpected: true,
                })
              }
              className="flex items-center gap-1 rounded border border-sky-500 px-2.5 py-1 text-sky-700 dark:text-sky-300 hover:bg-sky-50 dark:hover:bg-sky-950/30"
            >
              <CloudRain className="h-3.5 w-3.5" /> Inject Rain on Field A
            </button>
            <button
              type="button"
              onClick={() => {
                const sm = live.sensors.find((s) => s.sensor_type === 'soil_moisture');
                if (sm) {
                  action('/events/fault', 'POST', {
                    sensor_id: sm.id,
                    fault_type: 'spike',
                    start_tick: live.current_tick,
                    end_tick: live.current_tick + 24,
                    severity: 1.5,
                  });
                }
              }}
              className="flex items-center gap-1 rounded border border-amber-500 px-2.5 py-1 text-amber-700 dark:text-amber-300 hover:bg-amber-50 dark:hover:bg-amber-950/30"
            >
              <Zap className="h-3.5 w-3.5" /> Inject Sensor Spike
            </button>
            <button
              type="button"
              onClick={() =>
                action('/events/replenish', 'POST', {
                  amount_liters: 500,
                  reason: 'Operator emergency water tanker refill',
                })
              }
              className="flex items-center gap-1 rounded border border-agri-600 px-2.5 py-1 text-agri-700 dark:text-agri-300 hover:bg-agri-50"
            >
              <PlusCircle className="h-3.5 w-3.5" /> +500 L Tank Refill
            </button>
          </div>
        </div>
      )}

      {/* Live Digital Twin */}
      {live && <FarmTwin3D state={live} />}

      {/* Live Reallocation & Event Stream */}
      {live && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
          <div className="panel p-4 space-y-2">
            <h2 className="text-sm font-semibold">Live Decision &amp; System Events</h2>
            <div className="max-h-56 overflow-y-auto space-y-1.5">
              {live.recent_events.length === 0 ? (
                <div className="text-[var(--text-muted)]">No simulation events yet.</div>
              ) : (
                [...live.recent_events].reverse().map((ev) => (
                  <div key={ev.id} className="panel-muted p-2">
                    <div className="flex justify-between text-[11px] text-[var(--text-muted)]">
                      <span className="font-semibold">{ev.event_type}</span>
                      <span>Tick {ev.tick}</span>
                    </div>
                    <div>{ev.message}</div>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="panel p-4 space-y-2">
            <h2 className="text-sm font-semibold">Dynamic Irrigation Rights Reallocations</h2>
            <div className="max-h-56 overflow-y-auto space-y-1.5">
              {live.reallocations.length === 0 ? (
                <div className="text-[var(--text-muted)]">
                  No reallocations triggered yet (inject rainfall over a scheduled field to observe freeze &amp; reassignment).
                </div>
              ) : (
                live.reallocations.map((r, i) => (
                  <div key={i} className="panel-muted p-2 border-l-2 border-l-sky-600">
                    <div className="font-medium">
                      +{r.reallocated_liters} L → {r.destination_field_name} (Tick {r.tick})
                    </div>
                    <div className="text-[var(--text-muted)]">{r.reason}</div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Completed Research Results & Matplotlib Plots */}
      {results && (
        <div className="space-y-5 pt-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BrandLogo variant="symbol" size="sm" />
              <h2 className="text-base font-semibold">Completed Job Research Report</h2>
            </div>
            <div className="flex gap-2 text-xs">
              <button
                type="button"
                onClick={() => downloadFile('csv')}
                className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 hover:bg-[var(--surface-muted)]"
              >
                <Download className="h-3.5 w-3.5" /> Export CSV
              </button>
              <button
                type="button"
                onClick={() => downloadFile('json')}
                className="flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 hover:bg-[var(--surface-muted)]"
              >
                <Download className="h-3.5 w-3.5" /> Export JSON
              </button>
            </div>
          </div>

          {/* Summary KPI Strip */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
            <div className="panel p-3">
              <div className="text-[var(--text-muted)]">Water Consumed</div>
              <div className="text-lg font-semibold">{String(results.summary.total_water_consumed_l)} L</div>
            </div>
            <div className="panel p-3">
              <div className="text-[var(--text-muted)]">Remaining Tank</div>
              <div className="text-lg font-semibold">{String(results.summary.remaining_water_l)} L</div>
            </div>
            <div className="panel p-3">
              <div className="text-[var(--text-muted)]">Fault Detection F1</div>
              <div className="text-lg font-semibold">{results.metrics.classification.f1_score}</div>
            </div>
            <div className="panel p-3">
              <div className="text-[var(--text-muted)]">Unique Irrigated Area</div>
              <div className="text-lg font-semibold">
                {String(results.summary.unique_irrigated_area_m2)} / {String(results.summary.total_farm_area_m2)} m²
              </div>
            </div>
            <div className="panel p-3">
              <div className="text-[var(--text-muted)]">Ledger Reconciled</div>
              <div className="text-lg font-semibold">
                {results.metrics.ledger_reconciliation.is_reconciled ? 'YES (Verified)' : 'FAILED'}
              </div>
            </div>
          </div>

          {/* Field-wise Summary Table */}
          <div className="panel p-4 overflow-x-auto">
            <h3 className="text-sm font-semibold mb-2">Field-Wise Agricultural &amp; Irrigation Summary</h3>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                  <th className="py-1.5 pr-3">Field</th>
                  <th className="py-1.5 pr-3">Crop / Soil</th>
                  <th className="py-1.5 pr-3">Events</th>
                  <th className="py-1.5 pr-3">Consumed (L)</th>
                  <th className="py-1.5 pr-3">End Unmet (L)</th>
                  <th className="py-1.5 pr-3">Sensor Faults</th>
                  <th className="py-1.5 pr-3">Coverage</th>
                  <th className="py-1.5">Target Compliance</th>
                </tr>
              </thead>
              <tbody>
                {results.field_summaries.map((fs) => (
                  <tr key={fs.field_id} className="border-b border-[var(--border)] last:border-0">
                    <td className="py-2 pr-3 font-medium">{fs.field_name}</td>
                    <td className="py-2 pr-3">{formatCrop(fs.crop_type)} / {formatSoil(fs.soil_type)}</td>
                    <td className="py-2 pr-3 tabular-nums">{fs.irrigation_events}</td>
                    <td className="py-2 pr-3 tabular-nums">{fs.water_consumed_l} L</td>
                    <td className="py-2 pr-3 tabular-nums">{fs.unmet_demand_l} L</td>
                    <td className="py-2 pr-3 tabular-nums">{fs.sensor_faults}</td>
                    <td className="py-2 pr-3 tabular-nums">{fs.coverage_pct}% ({fs.unique_covered_area_m2} m²)</td>
                    <td className="py-2 tabular-nums">{fs.target_compliance_pct}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Matplotlib Research Plots */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {Object.keys(results.plots).map((plotKey) => (
              <AuthenticatedPlotImage key={plotKey} jobId={id} plotKey={plotKey} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function AuthenticatedPlotImage({ jobId, plotKey }: { jobId: string; plotKey: string }) {
  const token = useAuthStore((s) => s.token);
  const [src, setSrc] = useState<string>('');
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let objectUrl = '';
    fetch(`${API_BASE_URL}/api/jobs/${jobId}/plots/${plotKey}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.blob() : null))
      .then((blob) => {
        if (!active) return;
        if (blob) {
          objectUrl = URL.createObjectURL(blob);
          setSrc(objectUrl);
        } else {
          setFailed(true);
        }
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [jobId, plotKey, token]);

  return (
    <div className="panel p-3 space-y-2">
      <div className="text-xs font-semibold capitalize">{plotKey.replaceAll('_', ' ')}</div>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={plotKey} className="w-full rounded border border-[var(--border)]" />
      ) : failed ? (
        <div className="h-48 flex items-center justify-center text-xs text-[var(--text-muted)]">
          Plot preview unavailable
        </div>
      ) : (
        <div className="h-48 flex items-center justify-center text-xs text-[var(--text-muted)]">
          Loading plot...
        </div>
      )}
    </div>
  );
}
