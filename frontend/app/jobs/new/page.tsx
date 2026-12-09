'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, Play } from 'lucide-react';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { apiFetch } from '@/lib/api';
import { formatAlgorithm, formatCrop, formatSoil } from '@/lib/formatters';
import { useAuthStore } from '@/stores/authStore';
import type { Farm, FarmBundle, SimulationJob } from '@/types/agrinexus';

interface FaultEntry {
  sensor_id: string;
  fault_type: string;
  start_tick: number;
  end_tick: number;
  severity: number;
}

export default function NewJobWizardPage() {
  const router = useRouter();
  const setActiveJobId = useAuthStore((s) => s.setActiveJobId);

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [selectedFarmId, setSelectedFarmId] = useState<string>('');
  const [faults, setFaults] = useState<FaultEntry[]>([]);
  const [sensorNoiseScale, setSensorNoiseScale] = useState(1.0);

  // Step 3 settings
  const [jobName, setJobName] = useState('7-Day Multi-Field Reliability Trial');
  const [durationDays, setDurationDays] = useState(7);
  const [tickMinutes, setTickMinutes] = useState(5);
  const [waterBudget, setWaterBudget] = useState(1000);
  const [pumpCapacity, setPumpCapacity] = useState(120);
  const [algorithm, setAlgorithm] = useState<'proposed' | 'soil_threshold' | 'fixed_schedule'>('proposed');
  const [weatherProfile, setWeatherProfile] = useState('temperate_mixed');
  const [randomSeed, setRandomSeed] = useState(42);
  const [forecastHorizon, setForecastHorizon] = useState(12);
  const [includeRainEvent, setIncludeRainEvent] = useState(true);
  const [rainStartHour, setRainStartHour] = useState(18);
  const [rainIntensity, setRainIntensity] = useState(18);
  const [fastMode, setFastMode] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const { data: farms = [] } = useQuery({
    queryKey: ['farms'],
    queryFn: () => apiFetch<Farm[]>('/api/farms'),
  });

  const activeFarmId = selectedFarmId || farms[0]?.id || '';

  const { data: bundle } = useQuery({
    queryKey: ['farm-bundle', activeFarmId],
    queryFn: () => apiFetch<FarmBundle>(`/api/farms/${activeFarmId}`),
    enabled: Boolean(activeFarmId),
  });

  function toggleRandomFaultySensors(count: number) {
    if (!bundle) return;
    const smSensors = bundle.sensors.filter((s) => s.sensor_type === 'soil_moisture');
    const chosen = smSensors.slice(0, count);
    const totalTicks = Math.floor((durationDays * 24 * 60) / tickMinutes);
    setFaults(
      chosen.map((s, idx) => ({
        sensor_id: s.id,
        fault_type: idx % 2 === 0 ? 'spike' : 'stuck',
        start_tick: Math.min(totalTicks - 10, 12 + idx * 18),
        end_tick: Math.min(totalTicks, 120 + idx * 18),
        severity: 1.3,
      }))
    );
  }

  function addFaultRow() {
    if (!bundle || bundle.sensors.length === 0) return;
    const first = bundle.sensors.find((s) => s.sensor_type === 'soil_moisture') || bundle.sensors[0];
    setFaults((prev) => [
      ...prev,
      {
        sensor_id: first.id,
        fault_type: 'spike',
        start_tick: 6,
        end_tick: 120,
        severity: 1.2,
      },
    ]);
  }

  const totalArea = bundle ? bundle.fields.reduce((acc, f) => acc + f.area_m2, 0) : 0;
  const recommendedBudget = Math.round(totalArea * 12.0 * (durationDays / 7));
  const scarcityWarning = waterBudget < recommendedBudget * 0.45;

  async function handleLaunch(runFast: boolean) {
    if (!activeFarmId) return;
    setError('');
    setSubmitting(true);
    try {
      const ticksPerHour = Math.floor(60 / tickMinutes);
      const weatherEvents = includeRainEvent && bundle?.fields[0]
        ? [
            {
              start_tick: rainStartHour * ticksPerHour,
              end_tick: (rainStartHour + 3) * ticksPerHour,
              condition: 'heavy_rain',
              rainfall_mm_per_hour: rainIntensity,
              field_ids: [bundle.fields[0].id],
              unexpected: true,
            },
          ]
        : [];

      const res = await apiFetch<{ job: SimulationJob; budget_warning: string | null }>(
        '/api/jobs',
        {
          method: 'POST',
          body: JSON.stringify({
            farm_id: activeFarmId,
            name: jobName,
            algorithm,
            duration_days: durationDays,
            tick_minutes: tickMinutes,
            initial_water_budget_l: waterBudget,
            max_pump_capacity_l_min: pumpCapacity,
            forecast_horizon_hours: forecastHorizon,
            weather_profile: weatherProfile,
            random_seed: randomSeed,
            sensor_noise_scale: sensorNoiseScale,
            fault_config: faults,
            weather_events: weatherEvents,
            start_immediately: true,
            fast_mode: runFast,
          }),
        }
      );
      setActiveJobId(res.job.id);
      router.push(`/jobs/${res.job.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create job');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="max-w-4xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Simulation Job Configuration Wizard</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Step {step} of 3 — {step === 1 ? 'Choose Virtual Farm' : step === 2 ? 'Configure Sensors & Faults' : 'Configure Job & Execute'}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => {
              setJobName('7-Day Fault + Rain Demo');
              setDurationDays(7);
              setWaterBudget(1000);
              setWeatherProfile('temperate_mixed');
              setIncludeRainEvent(true);
              toggleRandomFaultySensors(1);
              setStep(3);
            }}
            className="rounded border border-agri-600 px-2.5 py-1 text-agri-600 hover:bg-agri-50"
          >
            Preset: 7-Day Fault + Rain
          </button>
          <button
            type="button"
            onClick={() => {
              setJobName('Scarce Water 600L Stress Test');
              setDurationDays(5);
              setWaterBudget(600);
              setWeatherProfile('hot_dry');
              setIncludeRainEvent(false);
              toggleRandomFaultySensors(0);
              setStep(3);
            }}
            className="rounded border border-[var(--border)] px-2.5 py-1 hover:bg-[var(--surface-muted)]"
          >
            Preset: Scarce Water (600 L)
          </button>
          <button
            type="button"
            onClick={() => {
              setJobName('Full Supply 7-Day Irrigation Trial');
              setDurationDays(7);
              setWaterBudget(Math.max(25000, recommendedBudget));
              setWeatherProfile('temperate_mixed');
              setIncludeRainEvent(true);
              toggleRandomFaultySensors(1);
              setStep(3);
            }}
            className="rounded border border-agri-600/60 px-2.5 py-1 text-agri-600 hover:bg-agri-50 dark:hover:bg-agri-950/30"
          >
            Preset: Full Supply (7d)
          </button>
        </div>
      </div>

      {/* Stepper Header */}
      <div className="grid grid-cols-3 gap-2 text-xs font-medium">
        {[
          { n: 1, label: '01 — Choose Farm' },
          { n: 2, label: '02 — Configure Sensors' },
          { n: 3, label: '03 — Configure Job' },
        ].map((item) => (
          <button
            key={item.n}
            type="button"
            onClick={() => setStep(item.n as 1 | 2 | 3)}
            className={`rounded border px-3 py-2 text-left ${
              step === item.n
                ? 'border-agri-600 bg-agri-600 text-white'
                : 'border-[var(--border)] bg-[var(--surface)]'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {step === 1 && (
        <div className="panel p-5 space-y-4">
          <div className="space-y-2">
            <label className="block text-xs font-semibold">Select Farm Configuration</label>
            <select
              value={activeFarmId}
              onChange={(e) => setSelectedFarmId(e.target.value)}
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm"
            >
              {farms.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} ({f.source_type}, {f.field_count ?? 0} fields, {f.total_area_m2} m²)
                </option>
              ))}
            </select>
          </div>

          {bundle && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                <div className="panel-muted p-3">
                  <div className="text-[var(--text-muted)]">Fields</div>
                  <div className="text-base font-semibold">{bundle.fields.length}</div>
                </div>
                <div className="panel-muted p-3">
                  <div className="text-[var(--text-muted)]">Total Farm Area</div>
                  <div className="text-base font-semibold">{totalArea.toFixed(0)} m²</div>
                </div>
                <div className="panel-muted p-3">
                  <div className="text-[var(--text-muted)]">Sensors / Sprinklers</div>
                  <div className="text-base font-semibold">
                    {bundle.sensors.length} / {bundle.sprinklers.length}
                  </div>
                </div>
                <div className="panel-muted p-3">
                  <div className="text-[var(--text-muted)]">Tank Capacity</div>
                  <div className="text-base font-semibold">
                    {bundle.tanks[0]?.capacity_liters ?? 0} L
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                      <th className="py-1.5">Field</th>
                      <th className="py-1.5">Area (m²)</th>
                      <th className="py-1.5">Crop</th>
                      <th className="py-1.5">Soil</th>
                      <th className="py-1.5">Initial VWC</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bundle.fields.map((fld) => (
                      <tr key={fld.id} className="border-b border-[var(--border)] last:border-0">
                        <td className="py-1.5 font-medium">{fld.name}</td>
                        <td className="py-1.5 tabular-nums">{fld.area_m2}</td>
                        <td className="py-1.5">{formatCrop(fld.crop_type)}</td>
                        <td className="py-1.5">{formatSoil(fld.soil_type)}</td>
                        <td className="py-1.5 tabular-nums">{(fld.initial_vwc * 100).toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="flex items-center gap-1 rounded bg-agri-600 px-4 py-2 text-xs font-medium text-white hover:bg-agri-700"
            >
              Next: Configure Sensors <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {step === 2 && bundle && (
        <div className="panel p-5 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold">Sensor Fault Injection &amp; Noise Profile</div>
              <div className="text-[var(--text-muted)]">
                Configure 0 or more faulty sensors with fault type, start/end tick, and severity
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => toggleRandomFaultySensors(0)}
                className="rounded border border-[var(--border)] px-2.5 py-1 hover:bg-[var(--surface-muted)]"
              >
                All Normal (0 Faults)
              </button>
              <button
                type="button"
                onClick={() => toggleRandomFaultySensors(1)}
                className="rounded border border-[var(--border)] px-2.5 py-1 hover:bg-[var(--surface-muted)]"
              >
                1 Faulty Sensor
              </button>
              <button
                type="button"
                onClick={() => toggleRandomFaultySensors(2)}
                className="rounded border border-[var(--border)] px-2.5 py-1 hover:bg-[var(--surface-muted)]"
              >
                2 Faulty Sensors
              </button>
              <button
                type="button"
                onClick={addFaultRow}
                className="rounded bg-agri-600 px-2.5 py-1 text-white hover:bg-agri-700"
              >
                + Add Custom Fault
              </button>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <label className="font-medium">Global Sensor Noise Scale:</label>
            <input
              type="number"
              step={0.1}
              min={0}
              max={5}
              value={sensorNoiseScale}
              onChange={(e) => setSensorNoiseScale(Number(e.target.value))}
              className="w-20 rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
            />
          </div>

          {faults.length === 0 ? (
            <div className="panel-muted p-4 text-[var(--text-muted)]">
              No faults configured — all {bundle.sensors.length} virtual sensors will operate with baseline measurement noise.
            </div>
          ) : (
            <div className="space-y-2">
              {faults.map((f, idx) => (
                <div key={idx} className="grid grid-cols-2 md:grid-cols-6 gap-2 items-center panel-muted p-2.5">
                  <select
                    value={f.sensor_id}
                    onChange={(e) =>
                      setFaults((prev) => prev.map((x, i) => (i === idx ? { ...x, sensor_id: e.target.value } : x)))
                    }
                    className="col-span-2 rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
                  >
                    {bundle.sensors.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.sensor_type})
                      </option>
                    ))}
                  </select>
                  <select
                    value={f.fault_type}
                    onChange={(e) =>
                      setFaults((prev) => prev.map((x, i) => (i === idx ? { ...x, fault_type: e.target.value } : x)))
                    }
                    className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
                  >
                    {['spike', 'drop', 'stuck', 'missing', 'disconnection', 'noise', 'drift', 'impossible', 'stale', 'intermittent', 'inconsistent_neighbor'].map((t) => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </select>
                  <input
                    type="number"
                    value={f.start_tick}
                    min={0}
                    onChange={(e) =>
                      setFaults((prev) => prev.map((x, i) => (i === idx ? { ...x, start_tick: Number(e.target.value) } : x)))
                    }
                    placeholder="Start tick"
                    className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
                  />
                  <input
                    type="number"
                    value={f.end_tick}
                    min={1}
                    onChange={(e) =>
                      setFaults((prev) => prev.map((x, i) => (i === idx ? { ...x, end_tick: Number(e.target.value) } : x)))
                    }
                    placeholder="End tick"
                    className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
                  />
                  <button
                    type="button"
                    onClick={() => setFaults((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-red-600 hover:underline text-left"
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(1)}
              className="flex items-center gap-1 rounded border border-[var(--border)] px-4 py-2 font-medium"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back
            </button>
            <button
              type="button"
              onClick={() => setStep(3)}
              className="flex items-center gap-1 rounded bg-agri-600 px-4 py-2 font-medium text-white hover:bg-agri-700"
            >
              Next: Simulation Settings <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="panel p-5 space-y-4 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium mb-1">Job Name</label>
              <input
                value={jobName}
                onChange={(e) => setJobName(e.target.value)}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">Irrigation Strategy / Algorithm</label>
              <select
                value={algorithm}
                onChange={(e) => setAlgorithm(e.target.value as 'proposed' | 'soil_threshold' | 'fixed_schedule')}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              >
                <option value="proposed">Method C — Apollo AgriNexus (Reliability-Aware)</option>
                <option value="soil_threshold">Baseline B — Soil Moisture Threshold</option>
                <option value="fixed_schedule">Baseline A — Fixed Schedule</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">Duration (Simulated Days)</label>
              <input
                type="number"
                min={1}
                max={30}
                value={durationDays}
                onChange={(e) => setDurationDays(Number(e.target.value))}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">Simulation Tick (Minutes)</label>
              <select
                value={tickMinutes}
                onChange={(e) => setTickMinutes(Number(e.target.value))}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              >
                <option value={5}>5 minutes (default)</option>
                <option value={10}>10 minutes</option>
                <option value={15}>15 minutes</option>
                <option value={30}>30 minutes</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">Initial Water Budget (Litres)</label>
              <input
                type="number"
                min={0}
                value={waterBudget}
                onChange={(e) => setWaterBudget(Number(e.target.value))}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">Max Pump Capacity (L/min)</label>
              <input
                type="number"
                min={5}
                value={pumpCapacity}
                onChange={(e) => setPumpCapacity(Number(e.target.value))}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">Weather Profile</label>
              <select
                value={weatherProfile}
                onChange={(e) => setWeatherProfile(e.target.value)}
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
              >
                <option value="temperate_mixed">Temperate Mixed</option>
                <option value="hot_dry">Hot &amp; Dry</option>
                <option value="sunny">Sunny</option>
                <option value="cloudy_humid">Cloudy &amp; Humid</option>
                <option value="monsoon_rain">Monsoon Rain</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block font-medium mb-1">Random Seed</label>
                <input
                  type="number"
                  value={randomSeed}
                  onChange={(e) => setRandomSeed(Number(e.target.value))}
                  className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Forecast Horizon (h)</label>
                <input
                  type="number"
                  min={3}
                  max={48}
                  value={forecastHorizon}
                  onChange={(e) => setForecastHorizon(Number(e.target.value))}
                  className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2"
                />
              </div>
            </div>
          </div>

          <div className="panel-muted p-3 space-y-2">
            <label className="flex items-center gap-2 font-medium">
              <input
                type="checkbox"
                checked={includeRainEvent}
                onChange={(e) => setIncludeRainEvent(e.target.checked)}
              />
              Schedule unexpected rainfall storm over Field A (tests dynamic schedule freeze &amp; reallocation)
            </label>
            {includeRainEvent && (
              <div className="grid grid-cols-2 gap-3 pl-5">
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)]">Start Hour Offset</label>
                  <input
                    type="number"
                    min={1}
                    value={rainStartHour}
                    onChange={(e) => setRainStartHour(Number(e.target.value))}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-muted)]">Intensity (mm/h)</label>
                  <input
                    type="number"
                    min={1}
                    value={rainIntensity}
                    onChange={(e) => setRainIntensity(Number(e.target.value))}
                    className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1"
                  />
                </div>
              </div>
            )}
          </div>

          {scarcityWarning && (
            <AlertBanner variant="warning">
              <strong>Water Budget Scarcity Notice:</strong> The configured {waterBudget} L budget is below the estimated {durationDays}-day multi-field demand (~{recommendedBudget} L for {totalArea.toFixed(0)} m²). Priority-based constrained allocation will govern water distribution.
            </AlertBanner>
          )}

          {bundle && (
            <div className="panel-muted p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
              <div>
                <div className="text-[var(--text-muted)]">Selected Farm</div>
                <div className="font-semibold truncate">{bundle.farm.name}</div>
              </div>
              <div>
                <div className="text-[var(--text-muted)]">Zones &amp; Faults</div>
                <div className="font-semibold">{bundle.fields.length} zones · {faults.length} faults</div>
              </div>
              <div>
                <div className="text-[var(--text-muted)]">Strategy</div>
                <div className="font-semibold truncate">{formatAlgorithm(algorithm)}</div>
              </div>
              <div>
                <div className="text-[var(--text-muted)]">Schedule Window</div>
                <div className="font-semibold">{durationDays}d · {tickMinutes}m ticks · {waterBudget} L</div>
              </div>
            </div>
          )}

          {error && <AlertBanner variant="error">{error}</AlertBanner>}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="flex items-center gap-1 rounded border border-[var(--border)] px-4 py-2 font-medium"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  setFastMode(false);
                  handleLaunch(false);
                }}
                className="flex items-center gap-1.5 rounded border border-agri-600 px-4 py-2 font-medium text-agri-600 hover:bg-agri-50"
              >
                <Play className="h-3.5 w-3.5" /> Run Live Stream
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  setFastMode(true);
                  handleLaunch(true);
                }}
                className="flex items-center gap-1.5 rounded bg-agri-600 px-4 py-2 font-medium text-white hover:bg-agri-700 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" /> {submitting && fastMode ? 'Running...' : 'Execute Full Simulation'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
