'use client';

import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Play } from 'lucide-react';
import { apiFetch } from '@/lib/api';

interface MLResponse {
  manifest: {
    status: string;
    trained_at?: string;
    dataset_counts?: Record<string, number>;
    metrics?: {
      expected_range?: {
        selected_model: string;
        calibrated_q90_half_width: number;
        candidates: Record<string, Record<string, number>>;
      };
      sensor_validity?: {
        selected_model: string;
        candidates: Record<string, Record<string, unknown>>;
      };
      soil_moisture_forecast?: {
        selected_model: string;
        candidates: Record<string, Record<string, number>>;
      };
    };
  };
  is_trained: boolean;
  active_versions: Record<string, string>;
}

export default function PredictionsPage() {
  const qc = useQueryClient();
  const [training, setTraining] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ['ml-models'],
    queryFn: () => apiFetch<MLResponse>('/api/ml/models'),
  });

  async function handleTrain() {
    setTraining(true);
    try {
      await apiFetch('/api/ml/train', { method: 'POST' });
      await qc.invalidateQueries({ queryKey: ['ml-models'] });
    } finally {
      setTraining(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">ML &amp; PyTorch Deep Learning Pipeline</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Expected-range regression, sensor validity classification, PyTorch GRU soil moisture forecasting, and weather ablation
          </p>
        </div>
        <button
          type="button"
          disabled={training}
          onClick={handleTrain}
          className="flex items-center gap-1.5 rounded bg-agri-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-agri-700 disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" /> {training ? 'Generating Dataset & Training...' : 'Train & Evaluate All Models'}
        </button>
      </div>

      {isLoading || !data ? (
        <div className="text-xs text-[var(--text-muted)]">Loading model registry...</div>
      ) : (
        <div className="space-y-4 text-xs">
          <div className="panel p-4 flex flex-wrap gap-6">
            <div>
              <div className="text-[var(--text-muted)]">Pipeline Status</div>
              <div className="font-semibold text-sm">{data.manifest.status}</div>
            </div>
            {Object.entries(data.active_versions).map(([k, v]) => (
              <div key={k}>
                <div className="text-[var(--text-muted)]">{k}</div>
                <div className="font-mono font-semibold">{v}</div>
              </div>
            ))}
          </div>

          {!data.is_trained && (
            <div className="panel-muted p-4 text-amber-800 dark:text-amber-200">
              Trained model artifacts not found yet — deterministic physics-informed fallbacks are active. Click &quot;Train &amp; Evaluate All Models&quot; above to run synthetic dataset generation and Scikit-learn + PyTorch GRU training.
            </div>
          )}

          {data.manifest.metrics?.expected_range && (
            <div className="panel p-4 space-y-2 overflow-x-auto">
              <h2 className="text-sm font-semibold">
                Model 2 — Expected Sensor Range Regression (Selected: {data.manifest.metrics.expected_range.selected_model}, Calibrated ±{data.manifest.metrics.expected_range.calibrated_q90_half_width})
              </h2>
              <table className="w-full">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                    <th className="py-1.5 pr-3">Candidate</th>
                    <th className="py-1.5 pr-3">MAE</th>
                    <th className="py-1.5 pr-3">RMSE</th>
                    <th className="py-1.5 pr-3">R²</th>
                    <th className="py-1.5 pr-3">90% Interval Coverage</th>
                    <th className="py-1.5">Avg Width</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.manifest.metrics.expected_range.candidates).map(([name, m]) => (
                    <tr key={name} className="border-b border-[var(--border)] last:border-0">
                      <td className="py-1.5 pr-3 font-medium">{name}</td>
                      <td className="py-1.5 pr-3">{m.mae}</td>
                      <td className="py-1.5 pr-3">{m.rmse}</td>
                      <td className="py-1.5 pr-3">{m.r2}</td>
                      <td className="py-1.5 pr-3">{m.interval_coverage}</td>
                      <td className="py-1.5">{m.avg_interval_width}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {data.manifest.metrics?.sensor_validity && (
            <div className="panel p-4 space-y-2 overflow-x-auto">
              <h2 className="text-sm font-semibold">
                Model 1 — Sensor Validity Classification (Selected: {data.manifest.metrics.sensor_validity.selected_model})
              </h2>
              <table className="w-full">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                    <th className="py-1.5 pr-3">Candidate</th>
                    <th className="py-1.5 pr-3">Accuracy</th>
                    <th className="py-1.5 pr-3">Precision (Fault)</th>
                    <th className="py-1.5 pr-3">Recall (Fault)</th>
                    <th className="py-1.5 pr-3">F1 (Fault)</th>
                    <th className="py-1.5 pr-3">FPR</th>
                    <th className="py-1.5">FNR (Missed Fault)</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.manifest.metrics.sensor_validity.candidates).map(([name, m]) => (
                    <tr key={name} className="border-b border-[var(--border)] last:border-0">
                      <td className="py-1.5 pr-3 font-medium">{name}</td>
                      <td className="py-1.5 pr-3">{String(m.accuracy)}</td>
                      <td className="py-1.5 pr-3">{String(m.precision_fault)}</td>
                      <td className="py-1.5 pr-3">{String(m.recall_fault)}</td>
                      <td className="py-1.5 pr-3">{String(m.f1_fault)}</td>
                      <td className="py-1.5 pr-3">{String(m.fpr)}</td>
                      <td className="py-1.5">{String(m.fnr)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {data.manifest.metrics?.soil_moisture_forecast && (
            <div className="panel p-4 space-y-2 overflow-x-auto">
              <h2 className="text-sm font-semibold">
                Model 3 &amp; 4 — Multi-Horizon Soil Moisture Forecasting &amp; Weather Ablation (Selected: {data.manifest.metrics.soil_moisture_forecast.selected_model})
              </h2>
              <table className="w-full">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                    <th className="py-1.5 pr-3">Model / Ablation</th>
                    <th className="py-1.5 pr-3">MAE (VWC)</th>
                    <th className="py-1.5 pr-3">RMSE (VWC)</th>
                    <th className="py-1.5">R²</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.manifest.metrics.soil_moisture_forecast.candidates).map(([name, m]) => (
                    <tr key={name} className="border-b border-[var(--border)] last:border-0">
                      <td className="py-1.5 pr-3 font-medium">{name}</td>
                      <td className="py-1.5 pr-3">{m.mae}</td>
                      <td className="py-1.5 pr-3">{m.rmse}</td>
                      <td className="py-1.5">{m.r2}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
