'use client';

import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Play } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '@/lib/api';
import type { Farm } from '@/types/agrinexus';

interface ScenarioDef {
  id: string;
  name: string;
  description: string;
  expected: string;
}

interface BenchmarkAggRow {
  algorithm: string;
  runs: number;
  mean_water_consumed_l: number;
  mean_unnecessary_irrigation_ticks: number;
  mean_missed_irrigation_ticks: number;
  mean_unmet_water_demand_l: number;
  mean_target_compliance_pct: number;
  mean_critical_duration_min: number;
  mean_reallocations: number;
  budget_violations: number;
  mean_fault_f1: number;
}

interface BenchmarkResult {
  id: string;
  scenario_name: string;
  seeds: number[];
  aggregated: BenchmarkAggRow[];
}

export default function AnalyticsPage() {
  const qc = useQueryClient();
  const [selectedFarmId, setSelectedFarmId] = useState('');
  const [selectedScenarioId, setSelectedScenarioId] = useState('scenario_01_normal');
  const [running, setRunning] = useState(false);
  const [latestBench, setLatestBench] = useState<BenchmarkResult | null>(null);

  const { data: farms = [] } = useQuery({
    queryKey: ['farms'],
    queryFn: () => apiFetch<Farm[]>('/api/farms'),
  });
  const farmId = selectedFarmId || farms[0]?.id || '';

  const { data: scenarios = [] } = useQuery({
    queryKey: ['scenarios', farmId],
    queryFn: () => apiFetch<ScenarioDef[]>(`/api/benchmarks/scenarios?farm_id=${farmId}`),
    enabled: Boolean(farmId),
  });

  const { data: history = [] } = useQuery({
    queryKey: ['benchmarks'],
    queryFn: () => apiFetch<Array<{ id: string; scenario_name: string; results: BenchmarkResult }>>('/api/benchmarks'),
  });

  async function runBenchmark() {
    if (!farmId) return;
    setRunning(true);
    try {
      const res = await apiFetch<BenchmarkResult>('/api/benchmarks/run', {
        method: 'POST',
        body: JSON.stringify({
          farm_id: farmId,
          scenario_id: selectedScenarioId,
          seeds: [42, 101, 202],
        }),
      });
      setLatestBench(res);
      qc.invalidateQueries({ queryKey: ['benchmarks'] });
    } finally {
      setRunning(false);
    }
  }

  const displayed = latestBench || history[0]?.results || null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Research Analytics &amp; Baseline Benchmarks</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Multi-seed comparative evaluation: Baseline A (Fixed Schedule) vs Baseline B (Threshold) vs Method C (Apollo AgriNexus)
          </p>
        </div>
      </div>

      {/* Benchmark Launcher */}
      <div className="panel p-4 flex flex-wrap items-end gap-3 text-xs">
        <div>
          <label className="block font-medium mb-1">Target Farm</label>
          <select
            value={farmId}
            onChange={(e) => setSelectedFarmId(e.target.value)}
            className="rounded border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5"
          >
            {farms.map((f) => (
              <option key={f.id} value={f.id}>{f.name}</option>
            ))}
          </select>
        </div>
        <div className="flex-1 min-w-[240px]">
          <label className="block font-medium mb-1">Canonical Test Scenario (20 Scenarios)</label>
          <select
            value={selectedScenarioId}
            onChange={(e) => setSelectedScenarioId(e.target.value)}
            className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5"
          >
            {scenarios.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
        </div>
        <button
          type="button"
          disabled={running || !farmId}
          onClick={runBenchmark}
          className="flex items-center gap-1.5 rounded bg-agri-600 px-4 py-1.5 font-medium text-white hover:bg-agri-700 disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" /> {running ? 'Running 3 Algos × 3 Seeds...' : 'Run Benchmark Comparison'}
        </button>
      </div>

      {displayed && (
        <div className="space-y-4">
          <div className="panel p-4 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-2">
              Comparative Results: {displayed.scenario_name} (Seeds: {displayed.seeds.join(', ')})
            </h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                  <th className="py-1.5 pr-3">Strategy</th>
                  <th className="py-1.5 pr-3">Mean Water (L)</th>
                  <th className="py-1.5 pr-3">Target Compliance (%)</th>
                  <th className="py-1.5 pr-3">Unnecessary Ticks</th>
                  <th className="py-1.5 pr-3">Missed Need Ticks</th>
                  <th className="py-1.5 pr-3">Critical Duration (m)</th>
                  <th className="py-1.5 pr-3">Reallocations</th>
                  <th className="py-1.5">Budget Violations</th>
                </tr>
              </thead>
              <tbody>
                {displayed.aggregated.map((row) => (
                  <tr key={row.algorithm} className="border-b border-[var(--border)] last:border-0">
                    <td className="py-2 pr-3 font-semibold">{row.algorithm}</td>
                    <td className="py-2 pr-3">{row.mean_water_consumed_l} L</td>
                    <td className="py-2 pr-3">{row.mean_target_compliance_pct}%</td>
                    <td className="py-2 pr-3">{row.mean_unnecessary_irrigation_ticks}</td>
                    <td className="py-2 pr-3">{row.mean_missed_irrigation_ticks}</td>
                    <td className="py-2 pr-3">{row.mean_critical_duration_min}</td>
                    <td className="py-2 pr-3">{row.mean_reallocations}</td>
                    <td className="py-2">{row.budget_violations}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel p-4">
            <h3 className="text-sm font-semibold mb-3">Visual Strategy Comparison</h3>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={displayed.aggregated}>
                  <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                  <XAxis dataKey="algorithm" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="mean_water_consumed_l" name="Water Consumed (L)" fill="#2e7d32" />
                  <Bar dataKey="mean_target_compliance_pct" name="Target Compliance (%)" fill="#0284c7" />
                  <Bar dataKey="mean_missed_irrigation_ticks" name="Missed Irrigation Ticks" fill="#dc2626" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* 20 Mandatory Scenarios Catalog */}
      <div className="panel p-4 space-y-2">
        <h2 className="text-sm font-semibold">Canonical Validation Scenarios ({scenarios.length})</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          {scenarios.map((s) => (
            <div key={s.id} className="panel-muted p-2.5">
              <div className="font-semibold">{s.name}</div>
              <div className="text-[var(--text-muted)]">{s.description}</div>
              <div className="mt-1 text-[11px]">Expected: {s.expected}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
