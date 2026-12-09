const CROP_NAMES: Record<string, string> = {
  wheat: 'Wheat',
  maize: 'Maize',
  tomato: 'Tomato',
  soybean: 'Soybean',
  cotton: 'Cotton',
  rice_upland: 'Upland Rice',
};

const SOIL_NAMES: Record<string, string> = {
  sandy_loam: 'Sandy Loam',
  loam: 'Loam',
  clay_loam: 'Clay Loam',
  silty_clay: 'Silty Clay',
  black_cotton: 'Black Cotton Soil',
};

const ALGORITHM_NAMES: Record<string, string> = {
  proposed: 'Method C — Apollo AgriNexus',
  soil_threshold: 'Baseline B — Soil Threshold',
  fixed_schedule: 'Baseline A — Fixed Schedule',
};

export function formatCrop(crop: string): string {
  return CROP_NAMES[crop] || crop.replaceAll('_', ' ');
}

export function formatSoil(soil: string): string {
  return SOIL_NAMES[soil] || soil.replaceAll('_', ' ');
}

export function formatAlgorithm(algo: string): string {
  return ALGORITHM_NAMES[algo] || algo.replaceAll('_', ' ');
}

export function formatShortTimestamp(iso: string | null | undefined): string {
  if (!iso) return '—';
  return iso.slice(0, 19).replace('T', ' ');
}
