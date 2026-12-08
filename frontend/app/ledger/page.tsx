'use client';

import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { LiveSimulationState, SimulationJob } from '@/types/agrinexus';

interface TankEntry {
  id: string;
  event_tick: number;
  event_timestamp: string;
  event_type: string;
  delta_physical_liters: number;
  delta_reserved_liters: number;
  physical_balance_after: number;
  reserved_balance_after: number;
  available_unreserved_after: number;
  reason: string;
}

interface IrrigationEntry {
  id: string;
  field_id: string | null;
  event_tick: number;
  event_timestamp: string;
  event_type: string;
  requested_liters: number;
  reserved_liters: number;
  released_liters: number;
  reallocated_liters: number;
  consumed_liters: number;
  previous_status: string;
  updated_status: string;
  reason: string;
}

export default function LedgerPage() {
  const { activeJobId, setActiveJobId } = useAuthStore();
  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs'],
    queryFn: () => apiFetch<SimulationJob[]>('/api/jobs'),
  });
  const jobId = activeJobId || jobs[0]?.id || '';

  const { data: live } = useQuery({
    queryKey: ['job-live', jobId],
    queryFn: () => apiFetch<LiveSimulationState>(`/api/jobs/${jobId}/live`),
    enabled: Boolean(jobId),
  });

  const { data: tankData } = useQuery({
    queryKey: ['tank-ledger', jobId],
    queryFn: () => apiFetch<{ entries: TankEntry[] }>(`/api/jobs/${jobId}/ledger/tank`),
    enabled: Boolean(jobId),
  });

  const { data: irrData } = useQuery({
    queryKey: ['irr-ledger', jobId],
    queryFn: () => apiFetch<{ entries: IrrigationEntry[] }>(`/api/jobs/${jobId}/ledger/irrigation`),
    enabled: Boolean(jobId),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Water Ledger &amp; Tank Accounting</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Append-only double-ledger accounting separating physical tank balance, outstanding reservations, and consumption
          </p>
        </div>
        {jobs.length > 0 && (
          <select
            value={jobId}
            onChange={(e) => setActiveJobId(e.target.value)}
            className="rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs"
          >
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>{j.name}</option>
            ))}
          </select>
        )}
      </div>

      {live && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
          <div className="panel p-3">
            <div className="text-[var(--text-muted)]">Physical Tank Balance</div>
            <div className="text-lg font-semibold">{live.tank.physical_balance_liters.toFixed(2)} L</div>
          </div>
          <div className="panel p-3">
            <div className="text-[var(--text-muted)]">Reserved Balance</div>
            <div className="text-lg font-semibold">{live.tank.reserved_balance_liters.toFixed(2)} L</div>
          </div>
          <div className="panel p-3">
            <div className="text-[var(--text-muted)]">Available Unreserved</div>
            <div className="text-lg font-semibold">{live.tank.available_unreserved_liters.toFixed(2)} L</div>
          </div>
          <div className="panel p-3">
            <div className="text-[var(--text-muted)]">Total Physical Consumed</div>
            <div className="text-lg font-semibold">{live.tank.total_consumed_liters.toFixed(2)} L</div>
          </div>
          <div className="panel p-3">
            <div className="text-[var(--text-muted)]">Invariant Reconciliation</div>
            <div className="text-lg font-semibold text-agri-600">
              {live.tank.is_reconciled ? 'VERIFIED' : 'MISMATCH'}
            </div>
          </div>
        </div>
      )}

      {/* Tank Ledger */}
      <div className="panel p-4 overflow-x-auto">
        <h2 className="text-sm font-semibold mb-2">Tank Ledger ({tankData?.entries.length ?? 0} entries)</h2>
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
              <th className="py-1.5 pr-3">Tick</th>
              <th className="py-1.5 pr-3">Event Type</th>
              <th className="py-1.5 pr-3">Δ Physical</th>
              <th className="py-1.5 pr-3">Δ Reserved</th>
              <th className="py-1.5 pr-3">Physical After</th>
              <th className="py-1.5 pr-3">Reserved After</th>
              <th className="py-1.5 pr-3">Unreserved After</th>
              <th className="py-1.5">Reason</th>
            </tr>
          </thead>
          <tbody>
            {(tankData?.entries || []).slice(-60).map((e) => (
              <tr key={e.id} className="border-b border-[var(--border)] last:border-0">
                <td className="py-1.5 pr-3">{e.event_tick}</td>
                <td className="py-1.5 pr-3 font-medium">{e.event_type}</td>
                <td className="py-1.5 pr-3">{e.delta_physical_liters}</td>
                <td className="py-1.5 pr-3">{e.delta_reserved_liters}</td>
                <td className="py-1.5 pr-3">{e.physical_balance_after} L</td>
                <td className="py-1.5 pr-3">{e.reserved_balance_after} L</td>
                <td className="py-1.5 pr-3">{e.available_unreserved_after} L</td>
                <td className="py-1.5 text-[var(--text-muted)]">{e.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Irrigation Ledger */}
      <div className="panel p-4 overflow-x-auto">
        <h2 className="text-sm font-semibold mb-2">Irrigation Ledger ({irrData?.entries.length ?? 0} entries)</h2>
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
              <th className="py-1.5 pr-3">Tick</th>
              <th className="py-1.5 pr-3">Event Type</th>
              <th className="py-1.5 pr-3">Field</th>
              <th className="py-1.5 pr-3">Reserved</th>
              <th className="py-1.5 pr-3">Released</th>
              <th className="py-1.5 pr-3">Reallocated</th>
              <th className="py-1.5 pr-3">Consumed</th>
              <th className="py-1.5">Reason</th>
            </tr>
          </thead>
          <tbody>
            {(irrData?.entries || []).slice(-60).map((e) => (
              <tr key={e.id} className="border-b border-[var(--border)] last:border-0">
                <td className="py-1.5 pr-3">{e.event_tick}</td>
                <td className="py-1.5 pr-3 font-medium">{e.event_type}</td>
                <td className="py-1.5 pr-3">{e.field_id ? e.field_id.slice(0, 8) : '-'}</td>
                <td className="py-1.5 pr-3">{e.reserved_liters} L</td>
                <td className="py-1.5 pr-3">{e.released_liters} L</td>
                <td className="py-1.5 pr-3">{e.reallocated_liters} L</td>
                <td className="py-1.5 pr-3">{e.consumed_liters} L</td>
                <td className="py-1.5 text-[var(--text-muted)]">{e.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
