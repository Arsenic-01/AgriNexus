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
import { AlertBanner } from '@/components/ui/AlertBanner';
import { apiFetch } from '@/lib/api';
import { formatAlgorithm } from '@/lib/formatters';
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
  const [error, setError] = useState('');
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
    setError('');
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
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Benchmark execution failed');
    } finally {
      setRunning(false);
    }
  }

  const displayed = latestBench || history[0]?.results || null;
  const chartData = (displayed?.aggregated || []).map((row) => ({
    ...row,
    strategy_label: formatAlgorithm(row.algorithm),
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Research Analytics &amp; Baseline Benchmarks</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Multi-seed comparison: Fixed Schedule (Baseline A) vs Soil Threshold (Baseline B) vs Apollo AgriNexus (Method C)
          </p>
        </div>
      </div>

      {error && <AlertBanner variant="error">{error}</AlertBanner>}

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
        <div className="flex-1 min-w-[220px]">
          <label className="block font-medium mb-1">Test Scenario ({scenarios.length} Scenarios)</label>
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
                    <td className="py-2 pr-3 font-semibold">{formatAlgorithm(row.algorithm)}</td>
                    <td className="py-2 pr-3 tabular-nums">{row.mean_water_consumed_l} L</td>
                    <td className="py-2 pr-3 tabular-nums">{row.mean_target_compliance_pct}%</td>
                    <td className="py-2 pr-3 tabular-nums">{row.mean_unnecessary_irrigation_ticks}</td>
                    <td className="py-2 pr-3 tabular-nums">{row.mean_missed_irrigation_ticks}</td>
                    <td className="py-2 pr-3 tabular-nums">{row.mean_critical_duration_min}</td>
                    <td className="py-2 pr-3 tabular-nums">{row.mean_reallocations}</td>
                    <td className="py-2 tabular-nums">{row.budget_violations}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel p-4">
            <h3 className="text-sm font-semibold mb-1">Visual Strategy Comparison (Dual Axis: Litres vs % / Ticks)</h3>
            <p className="text-[11px] text-[var(--text-muted)] mb-3">
              Left axis displays mean water consumed (L); right axis displays moisture target compliance (%) and missed need ticks.
            </p>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                  <XAxis dataKey="strategy_label" tick={{ fontSize: 11 }} />
                  <YAxis yAxisId="left" tick={{ fontSize: 11 }} label={{ value: 'Litres (L)', angle: -90, position: 'insideLeft', fontSize: 10 }} />
                  <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11 }} label={{ value: '% / Ticks', angle: 90, position: 'insideRight', fontSize: 10 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar yAxisId="left" dataKey="mean_water_consumed_l" name="Water Consumed (L)" fill="#2e7d32" />
                  <Bar yAxisId="right" dataKey="mean_target_compliance_pct" name="Target Compliance (%)" fill="#0284c7" />
                  <Bar yAxisId="right" dataKey="mean_missed_irrigation_ticks" name="Missed Irrigation Ticks" fill="#dc2626" />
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
              <div className="mt-1 text-[11px] text-agri-700 dark:text-agri-300">Expected: {s.expected}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
