'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, Play, StepForward, Zap } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { LiveSimulationState, SimulationJob } from '@/types/agrinexus';

interface FaultRecord {
  id: string;
  sensor_id: string;
  field_id: string | null;
  fault_type: string;
  severity: string;
  status: string;
  detection_tick: number;
  detection_time: string;
  reliability_score: number;
  observed_value: number | null;
  expected_value: number | null;
  expected_lower: number | null;
  expected_upper: number | null;
  possible_cause: string;
  suggested_solution: string;
  irrigation_impact: string;
}

export default function SensorsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { activeJobId, setActiveJobId } = useAuthStore();
  const [faultSensorId, setFaultSensorId] = useState('');
  const [faultType, setFaultType] = useState('spike');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs'],
    queryFn: () => apiFetch<SimulationJob[]>('/api/jobs'),
  });
  const selectedJob = jobs.find((j) => j.id === activeJobId) || jobs[0] || null;
  const jobId = selectedJob?.id || '';
  const jobStatus = selectedJob?.status || '';
  const isFinished = ['Completed', 'Cancelled', 'Failed'].includes(jobStatus);

  const { data: live } = useQuery({
    queryKey: ['job-live', jobId],
    queryFn: () => apiFetch<LiveSimulationState>(`/api/jobs/${jobId}/live`),
    enabled: Boolean(jobId),
    refetchInterval: jobStatus === 'Running' ? 2000 : false,
  });

  const { data: faults = [] } = useQuery({
    queryKey: ['job-faults', jobId],
    queryFn: () => apiFetch<FaultRecord[]>(`/api/jobs/${jobId}/faults`),
    enabled: Boolean(jobId),
    refetchInterval: jobStatus === 'Running' ? 2500 : false,
  });

  async function updateFaultStatus(faultId: string, status: string) {
    setError('');
    setFeedback('');
    setBusy(true);
    try {
      await apiFetch(`/api/jobs/${jobId}/faults/${faultId}`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      setFeedback(`Fault updated to "${status}".`);
      await qc.invalidateQueries({ queryKey: ['job-faults', jobId] });
      await qc.invalidateQueries({ queryKey: ['job-live', jobId] });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update fault status');
    } finally {
      setBusy(false);
    }
  }

  async function injectFault() {
    if (!jobId || !live) return;
    const target = faultSensorId || live.sensors[0]?.id;
    if (!target) return;
    setError('');
    setFeedback('');
    setBusy(true);
    try {
      await apiFetch(`/api/jobs/${jobId}/events/fault`, {
        method: 'POST',
        body: JSON.stringify({
          sensor_id: target,
          fault_type: faultType,
          start_tick: live.current_tick,
          end_tick: live.current_tick + 24,
          severity: 1.4,
        }),
      });
      const targetName = live.sensors.find((s) => s.id === target)?.name || target.slice(0, 8);
      setFeedback(
        jobStatus === 'Running'
          ? `Injected "${faultType}" on ${targetName} (ticks ${live.current_tick}–${live.current_tick + 24}).`
          : `Scheduled "${faultType}" on ${targetName} at tick ${live.current_tick}. Click "Step +3 Ticks" or "Start Live" to trigger detection.`
      );
      await qc.invalidateQueries({ queryKey: ['job-live', jobId] });
      await qc.invalidateQueries({ queryKey: ['job-faults', jobId] });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to inject fault');
    } finally {
      setBusy(false);
    }
  }

  async function stepOrStart(mode: 'step' | 'start') {
    if (!jobId) return;
    setError('');
    setBusy(true);
    try {
      await apiFetch(`/api/jobs/${jobId}/${mode === 'step' ? 'step?steps=3' : 'start'}`, {
        method: 'POST',
      });
      await qc.invalidateQueries({ queryKey: ['jobs'] });
      await qc.invalidateQueries({ queryKey: ['job-live', jobId] });
      await qc.invalidateQueries({ queryKey: ['job-faults', jobId] });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to advance job');
    } finally {
      setBusy(false);
    }
  }

  async function duplicateAsNewJob() {
    if (!jobId) return;
    setError('');
    setBusy(true);
    try {
      const dup = await apiFetch<SimulationJob>(`/api/jobs/${jobId}/duplicate`, { method: 'POST' });
      setActiveJobId(dup.id);
      await qc.invalidateQueries({ queryKey: ['jobs'] });
      setFeedback(`Created editable Draft copy "${dup.name}". You can now inject live faults and step or start it.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to duplicate job');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Sensors, Reliability &amp; Fault Management</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Live sensor health bands, expected-range deviations, corrective recommendations, and fault history
          </p>
        </div>
        {jobs.length > 0 && (
          <div className="flex items-center gap-2">
            <span className="rounded bg-[var(--surface-muted)] px-2 py-1 text-[11px] font-medium">
              {jobStatus}
            </span>
            <select
              value={jobId}
              onChange={(e) => setActiveJobId(e.target.value)}
              className="rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs"
            >
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.name} ({j.status})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded border border-red-400 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}
      {feedback && (
        <div className="rounded border border-agri-500 bg-agri-50 dark:bg-agri-900/30 px-3 py-2 text-xs text-agri-700 dark:text-agri-200">
          {feedback}
        </div>
      )}

      {live && (
        <>
          {/* Fault Injection Bar */}
          <div className="panel p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold">Inject Fault into Selected Job:</span>
              <select
                value={faultSensorId || live.sensors[0]?.id || ''}
                onChange={(e) => setFaultSensorId(e.target.value)}
                disabled={isFinished}
                className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1 disabled:opacity-50"
              >
                {live.sensors.map((s) => (
                  <option key={s.id} value={s.id}>{s.name} ({s.sensor_type})</option>
                ))}
              </select>
              <select
                value={faultType}
                onChange={(e) => setFaultType(e.target.value)}
                disabled={isFinished}
                className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1 disabled:opacity-50"
              >
                {['spike', 'drop', 'stuck', 'missing', 'noise', 'drift', 'impossible', 'stale', 'intermittent'].map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
              <button
                type="button"
                disabled={busy || isFinished}
                onClick={injectFault}
                className="flex items-center gap-1 rounded bg-amber-600 px-3 py-1 text-white hover:bg-amber-700 disabled:opacity-50"
              >
                <Zap className="h-3.5 w-3.5" /> Inject Fault
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {isFinished ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={duplicateAsNewJob}
                  className="flex items-center gap-1 rounded border border-agri-600 px-2.5 py-1 font-medium text-agri-600 hover:bg-agri-50 dark:hover:bg-agri-950/30"
                >
                  <Copy className="h-3.5 w-3.5" /> Duplicate as Editable Job
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    disabled={busy || jobStatus === 'Running'}
                    onClick={() => stepOrStart('step')}
                    className="flex items-center gap-1 rounded border border-[var(--border)] px-2.5 py-1 hover:bg-[var(--surface-muted)] disabled:opacity-50"
                  >
                    <StepForward className="h-3.5 w-3.5" /> Step +3 Ticks
                  </button>
                  <button
                    type="button"
                    disabled={busy || jobStatus === 'Running'}
                    onClick={() => stepOrStart('start')}
                    className="flex items-center gap-1 rounded bg-agri-600 px-2.5 py-1 text-white hover:bg-agri-700 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" /> Start Live
                  </button>
                  <button
                    type="button"
                    onClick={() => router.push(`/jobs/${jobId}`)}
                    className="rounded border border-[var(--border)] px-2.5 py-1 hover:bg-[var(--surface-muted)]"
                  >
                    View Job
                  </button>
                </>
              )}
            </div>
          </div>

          {/* Sensor Inventory */}
          <div className="panel p-4 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-2">
              Virtual Sensor Network ({live.sensors.length} nodes · Tick {live.current_tick}/{live.total_ticks})
            </h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                  <th className="py-1.5 pr-3">Name</th>
                  <th className="py-1.5 pr-3">Type</th>
                  <th className="py-1.5 pr-3">Coords (m)</th>
                  <th className="py-1.5 pr-3">Latest Reading</th>
                  <th className="py-1.5 pr-3">Reliability</th>
                  <th className="py-1.5">Status</th>
                </tr>
              </thead>
              <tbody>
                {live.sensors.map((s) => (
                  <tr key={s.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="py-2 pr-3 font-medium">{s.name}</td>
                    <td className="py-2 pr-3">{s.sensor_type}</td>
                    <td className="py-2 pr-3">({s.x_m}, {s.y_m})</td>
                    <td className="py-2 pr-3">{s.latest_reading ?? 'MISSING'} {s.unit}</td>
                    <td className="py-2 pr-3">{s.reliability_score}/100</td>
                    <td className="py-2">
                      <span
                        className={`rounded px-2 py-0.5 font-medium ${
                          s.validity_status === 'Valid'
                            ? 'bg-agri-100 text-agri-800 dark:bg-agri-900/40 dark:text-agri-200'
                            : s.validity_status === 'Degraded'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-red-100 text-red-800'
                        }`}
                      >
                        {s.validity_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Persistent Fault Incidents */}
      <div className="panel p-4 space-y-2.5 text-xs">
        <h2 className="text-sm font-semibold">Detected Sensor Fault History ({faults.length})</h2>
        {faults.length === 0 ? (
          <div className="text-[var(--text-muted)]">No sensor faults recorded for this job.</div>
        ) : (
          <div className="space-y-2">
            {faults.map((f) => (
              <div key={f.id} className="panel-muted p-3 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold">
                    Sensor {f.sensor_id.slice(0, 8)} · {f.fault_type} ({f.severity}) — Status: {f.status}
                  </div>
                  <div className="flex gap-1.5">
                    {['Acknowledged', 'Under Verification', 'Resolved'].map((st) => {
                      const active = f.status === st;
                      return (
                        <button
                          key={st}
                          type="button"
                          disabled={busy || active}
                          onClick={() => updateFaultStatus(f.id, st)}
                          className={`rounded border px-2 py-0.5 ${
                            active
                              ? 'border-agri-600 bg-agri-600 text-white'
                              : 'border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-muted)] disabled:opacity-50'
                          }`}
                        >
                          {st}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div>
                  Observed: <strong>{f.observed_value ?? 'MISSING'}</strong> · Expected: <strong>{f.expected_value}</strong> [{f.expected_lower} .. {f.expected_upper}] · Reliability: {f.reliability_score}/100
                </div>
                <div><strong>Possible Cause:</strong> {f.possible_cause}</div>
                <div><strong>Suggested Solution:</strong> {f.suggested_solution}</div>
                <div className="text-[var(--text-muted)]"><strong>Irrigation Impact:</strong> {f.irrigation_impact}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
