'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import type {
  LiveFieldState,
  LiveSimulationState,
  SensorConfig,
  SprinklerConfig,
} from '@/types/agrinexus';

interface Props {
  state: LiveSimulationState;
}

type SelectedEntity =
  | { kind: 'field'; item: LiveFieldState }
  | { kind: 'sensor'; item: SensorConfig }
  | { kind: 'sprinkler'; item: SprinklerConfig }
  | null;

type CameraPreset = 'iso' | 'top' | 'tank';

const STATUS_COLORS: Record<string, string> = {
  Healthy: '#22c55e',
  'Water Required': '#eab308',
  Critical: '#ef4444',
  Saturated: '#2563eb',
  Irrigating: '#0ea5e9',
  Frozen: '#64748b',
  Unknown: '#9ca3af',
};

const CROP_LABELS: Record<string, { label: string; swatch: string; desc: string }> = {
  tomato: { label: 'Tomato', swatch: '#ef4444', desc: 'Staked vines with exposed red tomatoes' },
  cotton: { label: 'Cotton', swatch: '#f8fafc', desc: 'Branching shrub with fluffy white bolls' },
  wheat: { label: 'Wheat', swatch: '#eab308', desc: 'Slender golden culms & drooping grain heads' },
  maize: { label: 'Maize', swatch: '#facc15', desc: 'Tall corn stalks, broad leaves & tassels' },
  rice_upland: { label: 'Upland Rice', swatch: '#4ade80', desc: 'Splayed emerald paddy tufts & water sheen' },
  soybean: { label: 'Soybean', swatch: '#84cc16', desc: 'Trifoliate legume leaves & pod clusters' },
};

function getFieldStatusKey(field: LiveFieldState): string {
  if (field.is_frozen) return 'Frozen';
  if (field.is_irrigating) return 'Irrigating';
  if (field.estimated_vwc === null) return 'Unknown';
  return field.water_status || 'Healthy';
}

function soilColorForMoisture(vwc: number | null): number {
  if (vwc === null) return 0x6b5b4e;
  if (vwc < 0.14) return 0x9b724d;
  if (vwc < 0.22) return 0x6f4d32;
  if (vwc < 0.34) return 0x452d1b;
  return 0x2a1b10;
}

function mergeParts(parts: THREE.BufferGeometry[]): THREE.BufferGeometry {
  const normalized = parts.map((g) => {
    const out = g.index ? g.toNonIndexed() : g.clone();
    if (out.getAttribute('uv')) out.deleteAttribute('uv');
    g.dispose();
    return out;
  });
  const merged = mergeGeometries(normalized, false);
  normalized.forEach((g) => g.dispose());
  return merged || new THREE.BoxGeometry(0.2, 0.2, 0.2);
}

function makeSoilTexture(): THREE.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, 256, 256);

  for (let y = 0; y < 256; y += 16) {
    ctx.fillStyle = y % 32 === 0 ? 'rgba(0,0,0,0.08)' : 'rgba(255,255,255,0.06)';
    ctx.fillRect(0, y, 256, 8);
  }
  let s = 1337;
  for (let i = 0; i < 4000; i++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    const x = s % 256;
    s = (s * 1664525 + 1013904223) >>> 0;
    const y = s % 256;
    ctx.fillStyle = i % 2 === 0 ? 'rgba(0,0,0,0.12)' : 'rgba(255,255,255,0.08)';
    ctx.fillRect(x, y, 2, 2);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(6, 6);
  return tex;
}

function makeDropletTexture(): THREE.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d')!;
  const grad = ctx.createRadialGradient(32, 32, 2, 32, 32, 30);
  grad.addColorStop(0, 'rgba(224, 242, 254, 1)');
  grad.addColorStop(0.45, 'rgba(56, 189, 248, 0.85)');
  grad.addColorStop(1, 'rgba(56, 189, 248, 0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(canvas);
}

function makeBadgeSprite(text: string, subtext?: string): THREE.Sprite {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = subtext ? 128 : 96;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  ctx.fillStyle = 'rgba(15, 23, 42, 0.86)';
  ctx.beginPath();
  ctx.roundRect(14, 10, 484, canvas.height - 20, 18);
  ctx.fill();
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.45)';
  ctx.lineWidth = 3;
  ctx.stroke();

  ctx.fillStyle = '#f8fafc';
  ctx.font = 'bold 27px system-ui, -apple-system, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 256, subtext ? 46 : canvas.height / 2, 456);

  if (subtext) {
    ctx.fillStyle = '#cbd5e1';
    ctx.font = '600 22px system-ui, -apple-system, sans-serif';
    ctx.fillText(subtext, 256, 86, 456);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(7.4, subtext ? 1.85 : 1.45, 1);
  return sprite;
}

interface CropVisualSpec {
  baseGeo: THREE.BufferGeometry;
  baseHealthyHex: number;
  baseStressHex: number;
  accentGeo: THREE.BufferGeometry;
  accentHealthyHex: number;
  accentStressHex: number;
  colStep: number;
  rowStep: number;
  hasWaterSheen?: boolean;
}

function buildCropVisualSpec(cropType: string): CropVisualSpec {
  switch (cropType) {
    case 'tomato': {
      // Open vine branches & separated leaf pads so hanging red tomatoes are 100% visible outside
      const baseParts: THREE.BufferGeometry[] = [];
      const stem = new THREE.CylinderGeometry(0.032, 0.045, 1.28, 6);
      stem.translate(0, 0.64, 0);
      baseParts.push(stem);

      const leafCoords: Array<[number, number, number, number, number]> = [
        [0.18, 0.48, 0.14, 0.4, 0.3],
        [-0.2, 0.56, -0.1, -0.4, -0.25],
        [0.06, 0.82, -0.22, 0.35, -0.3],
        [-0.14, 0.92, 0.2, -0.3, 0.35],
        [0.0, 1.18, 0.02, 0.1, 0.15],
      ];
      for (const [lx, ly, lz, rx, rz] of leafCoords) {
        const arm = new THREE.CylinderGeometry(0.018, 0.024, 0.32, 5);
        arm.rotateZ(-lx * 1.4);
        arm.rotateX(lz * 1.4);
        arm.translate(lx * 0.5, ly - 0.05, lz * 0.5);
        baseParts.push(arm);

        const pad = new THREE.SphereGeometry(0.2, 7, 6);
        pad.scale(1.15, 0.42, 0.95);
        pad.rotateX(rx);
        pad.rotateZ(rz);
        pad.translate(lx, ly, lz);
        baseParts.push(pad);
      }

      // 5 bright glossy tomato fruits suspended cleanly outside the foliage
      const accentParts: THREE.BufferGeometry[] = [];
      const fruitCoords: Array<[number, number, number, number]> = [
        [0.34, 0.42, 0.2, 0.135],
        [-0.33, 0.5, 0.22, 0.14],
        [0.28, 0.76, -0.28, 0.13],
        [-0.28, 0.82, -0.24, 0.125],
        [0.08, 1.04, 0.3, 0.12],
      ];
      for (const [fx, fy, fz, rad] of fruitCoords) {
        const fruit = new THREE.SphereGeometry(rad, 10, 8);
        fruit.scale(1.06, 0.9, 1.06);
        fruit.translate(fx, fy, fz);
        accentParts.push(fruit);
      }

      return {
        baseGeo: mergeParts(baseParts),
        baseHealthyHex: 0x15803d,
        baseStressHex: 0x657d32,
        accentGeo: mergeParts(accentParts),
        accentHealthyHex: 0xef4444,
        accentStressHex: 0xf97316,
        colStep: 1.9,
        rowStep: 1.8,
      };
    }

    case 'cotton': {
      // Open multi-branch shrub with tilted broad leaves & perched fluffy 3-lobed white cotton bolls
      const baseParts: THREE.BufferGeometry[] = [];
      const stem = new THREE.CylinderGeometry(0.035, 0.05, 0.92, 6);
      stem.translate(0, 0.46, 0);
      baseParts.push(stem);

      for (let i = 0; i < 4; i++) {
        const ang = (i / 4) * Math.PI * 2 + 0.3;
        const br = new THREE.CylinderGeometry(0.018, 0.026, 0.48, 5);
        br.rotateZ(-0.55);
        br.rotateY(ang);
        br.translate(Math.cos(ang) * 0.18, 0.56, Math.sin(ang) * 0.18);
        baseParts.push(br);

        const leaf = new THREE.SphereGeometry(0.22, 6, 5);
        leaf.scale(1.25, 0.25, 1.0);
        leaf.rotateZ(-0.3);
        leaf.rotateY(ang + 0.4);
        leaf.translate(Math.cos(ang) * 0.28, 0.46 + (i % 2) * 0.12, Math.sin(ang) * 0.28);
        baseParts.push(leaf);
      }

      const accentParts: THREE.BufferGeometry[] = [];
      const bollSites: Array<[number, number, number]> = [
        [0.3, 0.78, 0.12],
        [-0.26, 0.82, -0.18],
        [0.02, 0.96, 0.22],
      ];
      for (const [bx, by, bz] of bollSites) {
        for (const [dx, dy, dz] of [
          [0, 0.05, 0],
          [0.07, -0.02, 0.05],
          [-0.06, -0.02, -0.05],
        ]) {
          const puff = new THREE.IcosahedronGeometry(0.11, 1);
          puff.translate(bx + dx, by + dy, bz + dz);
          accentParts.push(puff);
        }
      }

      return {
        baseGeo: mergeParts(baseParts),
        baseHealthyHex: 0x166534,
        baseStressHex: 0x6b7c37,
        accentGeo: mergeParts(accentParts),
        accentHealthyHex: 0xffffff,
        accentStressHex: 0xe2e8f0,
        colStep: 1.9,
        rowStep: 1.8,
      };
    }

    case 'rice_upland': {
      // Natural splayed tussock of 9 narrow arching paddy grass blades + drooping pale-gold panicles
      const baseParts: THREE.BufferGeometry[] = [];
      for (let i = 0; i < 9; i++) {
        const ang = (i / 9) * Math.PI * 2;
        const tilt = 0.26 + (i % 3) * 0.14;
        const height = 0.78 + (i % 3) * 0.14;
        const blade = new THREE.ConeGeometry(0.065, height, 4);
        blade.scale(1.15, 1.0, 0.22);
        blade.translate(0, height * 0.5, 0);
        blade.rotateZ(-tilt);
        blade.rotateY(ang);
        baseParts.push(blade);
      }

      const accentParts: THREE.BufferGeometry[] = [];
      for (let i = 0; i < 3; i++) {
        const ang = (i / 3) * Math.PI * 2 + 0.4;
        const panicle = new THREE.CapsuleGeometry(0.032, 0.24, 3, 5);
        panicle.rotateZ(-0.68);
        panicle.rotateY(ang);
        panicle.translate(Math.cos(ang) * 0.22, 0.78, Math.sin(ang) * 0.22);
        accentParts.push(panicle);
      }

      return {
        baseGeo: mergeParts(baseParts),
        baseHealthyHex: 0x22c55e,
        baseStressHex: 0x84cc16,
        accentGeo: mergeParts(accentParts),
        accentHealthyHex: 0xfef08a,
        accentStressHex: 0xd9f99d,
        colStep: 1.35,
        rowStep: 1.35,
        hasWaterSheen: true,
      };
    }

    case 'soybean': {
      // Bushy multi-stemmed legume with angled trifoliate leaf paddles + hanging lime-tan pods
      const baseParts: THREE.BufferGeometry[] = [];
      for (let i = 0; i < 4; i++) {
        const ang = (i / 4) * Math.PI * 2 + 0.25;
        const stem = new THREE.CylinderGeometry(0.018, 0.025, 0.58, 5);
        stem.translate(0, 0.29, 0);
        stem.rotateZ(-0.28);
        stem.rotateY(ang);
        baseParts.push(stem);

        // Trifoliate 3-leaf spray
        for (const sub of [-0.38, 0, 0.38]) {
          const leaf = new THREE.SphereGeometry(0.14, 6, 5);
          leaf.scale(1.45, 0.18, 0.8);
          leaf.rotateZ(-0.22);
          leaf.rotateY(ang + sub);
          leaf.translate(Math.cos(ang + sub * 0.6) * 0.26, 0.48 + (i % 2) * 0.1, Math.sin(ang + sub * 0.6) * 0.26);
          baseParts.push(leaf);
        }
      }
      // Top crown leaves
      for (let i = 0; i < 3; i++) {
        const ang = (i / 3) * Math.PI * 2;
        const topLeaf = new THREE.SphereGeometry(0.13, 6, 5);
        topLeaf.scale(1.4, 0.18, 0.8);
        topLeaf.rotateY(ang);
        topLeaf.translate(Math.cos(ang) * 0.12, 0.68, Math.sin(ang) * 0.12);
        baseParts.push(topLeaf);
      }

      const accentParts: THREE.BufferGeometry[] = [];
      for (let i = 0; i < 4; i++) {
        const ang = (i / 4) * Math.PI * 2 + 0.65;
        const pod = new THREE.CapsuleGeometry(0.042, 0.16, 3, 6);
        pod.rotateZ(0.35);
        pod.rotateY(ang);
        pod.translate(Math.cos(ang) * 0.24, 0.34, Math.sin(ang) * 0.24);
        accentParts.push(pod);
      }

      return {
        baseGeo: mergeParts(baseParts),
        baseHealthyHex: 0x3f8f29,
        baseStressHex: 0x857f2d,
        accentGeo: mergeParts(accentParts),
        accentHealthyHex: 0xbef264,
        accentStressHex: 0xd97706,
        colStep: 1.55,
        rowStep: 1.5,
      };
    }

    case 'maize': {
      // Tall green corn stalk + 6 long arching broad leaf blades + side cobs & feathery top tassel
      const baseParts: THREE.BufferGeometry[] = [];
      const stalk = new THREE.CylinderGeometry(0.045, 0.08, 2.0, 7);
      stalk.translate(0, 1.0, 0);
      baseParts.push(stalk);

      for (let i = 0; i < 6; i++) {
        const ang = i * 2.1;
        const h = 0.55 + i * 0.22;
        const blade = new THREE.BoxGeometry(0.68, 0.03, 0.14);
        blade.translate(0.34, 0, 0);
        blade.rotateZ(-0.28);
        blade.rotateY(ang);
        blade.translate(0, h, 0);
        baseParts.push(blade);
      }

      const accentParts: THREE.BufferGeometry[] = [];
      // 2 golden ears (cobs) on sides
      for (const [ang, h] of [
        [0.4, 0.95],
        [3.4, 1.18],
      ]) {
        const cob = new THREE.CapsuleGeometry(0.075, 0.22, 4, 7);
        cob.rotateZ(-0.42);
        cob.rotateY(ang);
        cob.translate(Math.cos(ang) * 0.16, h, Math.sin(ang) * 0.16);
        accentParts.push(cob);
      }
      // Branched feathery top tassel
      for (let i = 0; i < 4; i++) {
        const ang = (i / 4) * Math.PI * 2;
        const spr = new THREE.CylinderGeometry(0.015, 0.025, 0.34, 4);
        spr.translate(0, 0.17, 0);
        spr.rotateZ(-0.32);
        spr.rotateY(ang);
        spr.translate(0, 1.98, 0);
        accentParts.push(spr);
      }

      return {
        baseGeo: mergeParts(baseParts),
        baseHealthyHex: 0x16a34a,
        baseStressHex: 0x848b2d,
        accentGeo: mergeParts(accentParts),
        accentHealthyHex: 0xfacc15,
        accentStressHex: 0xeab308,
        colStep: 1.75,
        rowStep: 1.7,
      };
    }

    default: {
      // wheat: 5-stem clustered slender culms + narrow base leaves + drooping golden grain spikes
      const baseParts: THREE.BufferGeometry[] = [];
      const accentParts: THREE.BufferGeometry[] = [];
      for (let i = 0; i < 5; i++) {
        const ang = (i / 5) * Math.PI * 2;
        const tilt = i === 0 ? 0.03 : 0.14;
        const h = 0.88 + (i % 2) * 0.1;
        const culm = new THREE.CylinderGeometry(0.018, 0.028, h, 5);
        culm.translate(0, h * 0.5, 0);
        culm.rotateZ(-tilt);
        culm.rotateY(ang);
        baseParts.push(culm);

        const tipX = Math.sin(tilt) * h * Math.cos(ang);
        const tipZ = -Math.sin(tilt) * h * Math.sin(ang);
        const tipY = Math.cos(tilt) * h;

        const ear = new THREE.CapsuleGeometry(0.042, 0.22, 3, 6);
        ear.rotateZ(-tilt - 0.26);
        ear.rotateY(ang);
        ear.translate(tipX, tipY + 0.08, tipZ);
        accentParts.push(ear);
      }
      for (let i = 0; i < 3; i++) {
        const ang = (i / 3) * Math.PI * 2 + 0.5;
        const grass = new THREE.ConeGeometry(0.045, 0.45, 4);
        grass.scale(1.0, 1.0, 0.25);
        grass.translate(0, 0.22, 0);
        grass.rotateZ(-0.45);
        grass.rotateY(ang);
        baseParts.push(grass);
      }

      return {
        baseGeo: mergeParts(baseParts),
        baseHealthyHex: 0xb48a28,
        baseStressHex: 0x92611b,
        accentGeo: mergeParts(accentParts),
        accentHealthyHex: 0xfacc15,
        accentStressHex: 0xd97706,
        colStep: 1.25,
        rowStep: 1.2,
      };
    }
  }
}

export function FarmTwin3D({ state }: Props) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const stateRef = useRef(state);

  const [selected, setSelected] = useState<SelectedEntity>(null);
  const [cameraPreset, setCameraPreset] = useState<CameraPreset>('iso');
  const [showCoverage, setShowCoverage] = useState(true);
  const [showPipes, setShowPipes] = useState(true);
  const [showLabels, setShowLabels] = useState(true);

  const overlayRef = useRef({ showCoverage: true, showPipes: true, showLabels: true });
  const cameraMoveRef = useRef<((preset: CameraPreset) => void) | null>(null);
  const zoomStepRef = useRef<((factor: number) => void) | null>(null);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    overlayRef.current = { showCoverage, showPipes, showLabels };
  }, [showCoverage, showPipes, showLabels]);

  const tankOrigX = state.tank.x_m ?? 8;
  const tankOrigY = state.tank.y_m ?? 45;

  const layoutKey = useMemo(() => {
    const f = state.fields
      .map((x) => `${x.id}:${x.x_m}:${x.y_m}:${x.width_m}:${x.length_m}:${x.crop_type}`)
      .join('|');
    const s = state.sensors.map((x) => `${x.id}:${x.x_m}:${x.y_m}`).join('|');
    const sp = state.sprinklers
      .map((x) => `${x.id}:${x.x_m}:${x.y_m}:${x.coverage_radius_m}`)
      .join('|');
    return `${f}::${s}::${sp}::tank:${tankOrigX}:${tankOrigY}`;
  }, [state.fields, state.sensors, state.sprinklers, tankOrigX, tankOrigY]);

  const farmBounds = useMemo(() => {
    const xs = state.fields.flatMap((f) => [f.x_m, f.x_m + f.width_m]).concat([tankOrigX - 8, tankOrigX + 10]);
    const zs = state.fields.flatMap((f) => [f.y_m, f.y_m + f.length_m]).concat([tankOrigY - 8, tankOrigY + 8]);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minZ = Math.min(...zs);
    const maxZ = Math.max(...zs);
    const cx = (minX + maxX) * 0.5;
    const cz = (minZ + maxZ) * 0.5;
    const spanX = Math.max(84, maxX - minX + 26);
    const spanZ = Math.max(76, maxZ - minZ + 24);
    const span = Math.max(spanX, spanZ);
    return { cx, cz, spanX, spanZ, span };
  }, [state.fields, tankOrigX, tankOrigY]);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const width = Math.max(320, container.clientWidth);
    const height = Math.max(360, container.clientHeight);

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.domElement.style.display = 'block';
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    container.replaceChildren(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xcde2ef);
    scene.fog = new THREE.Fog(0xcde2ef, 110, 290);

    const camera = new THREE.PerspectiveCamera(44, width / height, 0.5, 420);
    const tankSceneX = tankOrigX - farmBounds.cx;
    const tankSceneZ = tankOrigY - farmBounds.cz;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.maxPolarAngle = Math.PI / 2.08;
    controls.minDistance = 10;
    controls.maxDistance = 195;

    const applyCameraPreset = (preset: CameraPreset) => {
      const dist = Math.max(58, farmBounds.span * 0.86);
      if (preset === 'top') {
        camera.position.set(0.01, dist * 1.15, 0.01);
        controls.target.set(0, 0, 0);
      } else if (preset === 'tank') {
        camera.position.set(tankSceneX + 18, 15, tankSceneZ + 20);
        controls.target.set(tankSceneX + 1.5, 3, tankSceneZ);
      } else {
        camera.position.set(dist * 0.72, dist * 0.62, dist * 0.8);
        controls.target.set(0, 0, 0);
      }
      controls.update();
    };
    cameraMoveRef.current = applyCameraPreset;

    zoomStepRef.current = (factor: number) => {
      const offset = camera.position.clone().sub(controls.target);
      const len = offset.length();
      const nextLen = Math.max(controls.minDistance, Math.min(controls.maxDistance, len * factor));
      offset.setLength(nextLen);
      camera.position.copy(controls.target).add(offset);
      controls.update();
    };

    applyCameraPreset('iso');

    // Lighting
    const hemi = new THREE.HemisphereLight(0xe0f2fe, 0x4d6b3c, 0.88);
    scene.add(hemi);

    const sun = new THREE.DirectionalLight(0xfff4dc, 1.5);
    sun.position.set(58, 92, 46);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.camera.near = 10;
    sun.shadow.camera.far = 260;
    const d = Math.max(70, farmBounds.span * 0.65);
    sun.shadow.camera.left = -d;
    sun.shadow.camera.right = d;
    sun.shadow.camera.top = d;
    sun.shadow.camera.bottom = -d;
    sun.shadow.bias = -0.0005;
    scene.add(sun);

    const fill = new THREE.DirectionalLight(0xdbeafe, 0.38);
    fill.position.set(-45, 35, -50);
    scene.add(fill);

    // Terrain & Farm Pad
    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(460, 460),
      new THREE.MeshStandardMaterial({ color: 0x67874b, roughness: 0.96 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.06;
    ground.receiveShadow = true;
    scene.add(ground);

    const padW = farmBounds.spanX;
    const padZ = farmBounds.spanZ;
    const farmPad = new THREE.Mesh(
      new THREE.BoxGeometry(padW, 0.16, padZ),
      new THREE.MeshStandardMaterial({ color: 0x8ea471, roughness: 0.92 })
    );
    farmPad.position.set(0, -0.02, 0);
    farmPad.receiveShadow = true;
    scene.add(farmPad);

    const manifoldX = tankSceneX + 6;
    const accessTrack = new THREE.Mesh(
      new THREE.BoxGeometry(3.2, 0.04, padZ - 4),
      new THREE.MeshStandardMaterial({ color: 0xa8a29e, roughness: 0.95 })
    );
    accessTrack.position.set(manifoldX - 2.2, 0.07, 0);
    accessTrack.receiveShadow = true;
    scene.add(accessTrack);

    // Perimeter Post-and-Rail Wooden Fence + Windbreak Trees
    const postMat = new THREE.MeshStandardMaterial({ color: 0x6b4c32, roughness: 0.85 });
    const railMat = new THREE.MeshStandardMaterial({ color: 0x7c5a3c, roughness: 0.88 });
    const postGeo = new THREE.BoxGeometry(0.32, 1.35, 0.32);

    for (let x = -padW * 0.5; x <= padW * 0.5; x += 8) {
      for (const z of [-padZ * 0.5, padZ * 0.5]) {
        const p = new THREE.Mesh(postGeo, postMat);
        p.position.set(x, 0.67, z);
        p.castShadow = true;
        scene.add(p);
      }
    }
    for (let z = -padZ * 0.5 + 8; z < padZ * 0.5; z += 8) {
      for (const x of [-padW * 0.5, padW * 0.5]) {
        const p = new THREE.Mesh(postGeo, postMat);
        p.position.set(x, 0.67, z);
        p.castShadow = true;
        scene.add(p);
      }
    }
    for (const h of [0.45, 0.95]) {
      for (const z of [-padZ * 0.5, padZ * 0.5]) {
        const rail = new THREE.Mesh(new THREE.BoxGeometry(padW, 0.1, 0.12), railMat);
        rail.position.set(0, h, z);
        scene.add(rail);
      }
      for (const x of [-padW * 0.5, padW * 0.5]) {
        const rail = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.1, padZ), railMat);
        rail.position.set(x, h, 0);
        scene.add(rail);
      }
    }

    const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c3d28, roughness: 0.9 });
    const treeLeafA = new THREE.MeshStandardMaterial({ color: 0x2b6b34, roughness: 0.82 });
    const treeLeafB = new THREE.MeshStandardMaterial({ color: 0x3b8142, roughness: 0.82 });
    for (let i = 0; i < 8; i++) {
      const tx = -padW * 0.5 + ((i + 0.5) / 8) * padW;
      const tz = -padZ * 0.5 - 3.6;
      const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.44, 2.2, 7), trunkMat);
      trunk.position.set(tx, 1.1, tz);
      trunk.castShadow = true;
      const c1 = new THREE.Mesh(new THREE.ConeGeometry(2.1, 3.2, 8), treeLeafA);
      c1.position.set(tx, 3.2, tz);
      c1.castShadow = true;
      const c2 = new THREE.Mesh(new THREE.ConeGeometry(1.5, 2.5, 8), treeLeafB);
      c2.position.set(tx, 4.7, tz);
      c2.castShadow = true;
      scene.add(trunk, c1, c2);
    }

    const grid = new THREE.GridHelper(Math.ceil(farmBounds.span), Math.ceil(farmBounds.span / 5), 0x5f744d, 0x7b9166);
    grid.position.y = 0.075;
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.22;
    scene.add(grid);

    const soilTex = makeSoilTexture();
    const dropletTex = makeDropletTexture();
    const pickables: THREE.Object3D[] = [];

    // 1. Water Reservoir Tower, Ladder, Valve & Pump House
    const tankGroup = new THREE.Group();
    tankGroup.position.set(tankSceneX, 0, tankSceneZ);

    const concretePad = new THREE.Mesh(
      new THREE.CylinderGeometry(5.2, 5.5, 0.35, 24),
      new THREE.MeshStandardMaterial({ color: 0x8b95a1, roughness: 0.88 })
    );
    concretePad.position.y = 0.18;
    concretePad.receiveShadow = true;
    tankGroup.add(concretePad);

    const steelMat = new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.65, roughness: 0.35 });
    const legGeo = new THREE.CylinderGeometry(0.22, 0.26, 2.2, 10);
    for (const [lx, lz] of [
      [-2.4, -2.4],
      [2.4, -2.4],
      [-2.4, 2.4],
      [2.4, 2.4],
    ]) {
      const leg = new THREE.Mesh(legGeo, steelMat);
      leg.position.set(lx, 1.3, lz);
      leg.castShadow = true;
      tankGroup.add(leg);
    }

    const tankPlatform = new THREE.Mesh(new THREE.CylinderGeometry(4.2, 4.2, 0.26, 24), steelMat);
    tankPlatform.position.y = 2.4;
    tankPlatform.castShadow = true;
    tankGroup.add(tankPlatform);

    const tankShell = new THREE.Mesh(
      new THREE.CylinderGeometry(3.85, 3.85, 5.2, 28),
      new THREE.MeshStandardMaterial({
        color: 0xe2e8f0,
        transparent: true,
        opacity: 0.34,
        roughness: 0.18,
        metalness: 0.22,
      })
    );
    tankShell.position.y = 5.1;
    tankGroup.add(tankShell);

    const tankCap = new THREE.Mesh(
      new THREE.ConeGeometry(4.08, 0.95, 28),
      new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.55, roughness: 0.38 })
    );
    tankCap.position.y = 8.15;
    tankCap.castShadow = true;
    tankGroup.add(tankCap);

    const ladderMat = new THREE.MeshStandardMaterial({ color: 0xeab308, metalness: 0.4, roughness: 0.4 });
    for (const lx of [-0.32, 0.32]) {
      const rail = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 7.6, 6), ladderMat);
      rail.position.set(lx, 4.0, 3.98);
      tankGroup.add(rail);
    }
    for (let ly = 0.7; ly <= 7.5; ly += 0.65) {
      const rung = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.68, 6), ladderMat);
      rung.rotation.z = Math.PI / 2;
      rung.position.set(0, ly, 3.98);
      tankGroup.add(rung);
    }

    const waterColumn = new THREE.Mesh(
      new THREE.CylinderGeometry(3.6, 3.6, 4.9, 24),
      new THREE.MeshStandardMaterial({ color: 0x0284c7, transparent: true, opacity: 0.85, roughness: 0.12 })
    );
    waterColumn.position.y = 2.55;
    tankGroup.add(waterColumn);

    const pumpHouse = new THREE.Mesh(
      new THREE.BoxGeometry(3.4, 2.2, 3.4),
      new THREE.MeshStandardMaterial({ color: 0x3b7a44, roughness: 0.72 })
    );
    pumpHouse.position.set(5.1, 1.1, 0);
    pumpHouse.castShadow = true;
    pumpHouse.receiveShadow = true;
    tankGroup.add(pumpHouse);

    const pumpRoof = new THREE.Mesh(
      new THREE.BoxGeometry(3.8, 0.26, 3.8),
      new THREE.MeshStandardMaterial({ color: 0x1e293b })
    );
    pumpRoof.position.set(5.1, 2.3, 0);
    tankGroup.add(pumpRoof);

    const valveWheel = new THREE.Mesh(
      new THREE.TorusGeometry(0.32, 0.06, 8, 16),
      new THREE.MeshStandardMaterial({ color: 0xdc2626, roughness: 0.4 })
    );
    valveWheel.position.set(6.0, 0.9, 1.85);
    tankGroup.add(valveWheel);

    const tankLabel = makeBadgeSprite(
      `Tank: ${stateRef.current.tank.physical_balance_liters.toFixed(0)} L`
    );
    tankLabel.position.set(0, 10.1, 0);
    tankGroup.add(tankLabel);
    scene.add(tankGroup);

    // 2. Fields, Soil Beds, Botanical Multi-Part Crops, Pipes & Labels
    interface FieldMeshEntry {
      soilMat: THREE.MeshStandardMaterial;
      borderMat: THREE.MeshBasicMaterial;
      cropMat: THREE.MeshStandardMaterial;
      accentMat: THREE.MeshStandardMaterial;
      cropMesh: THREE.InstancedMesh;
      accentMesh: THREE.InstancedMesh;
      pipeMat: THREE.MeshStandardMaterial;
      spec: CropVisualSpec;
      baseTransforms: Array<{ x: number; z: number; rot: number; scale: number }>;
    }

    const fieldMeshes = new Map<string, FieldMeshEntry>();
    const pipeGroup = new THREE.Group();
    const labelGroup = new THREE.Group();
    scene.add(pipeGroup);
    scene.add(labelGroup);

    const allZ = stateRef.current.fields.flatMap((f) => [
      f.y_m - farmBounds.cz,
      f.y_m + f.length_m - farmBounds.cz,
    ]);
    const minFieldZ = Math.min(...allZ, tankSceneZ - 4);
    const maxFieldZ = Math.max(...allZ, tankSceneZ + 4);
    const spineLen = maxFieldZ - minFieldZ + 4;
    const spineMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.45, roughness: 0.45 });
    const spineMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, spineLen, 10), spineMat);
    spineMesh.rotation.x = Math.PI / 2;
    spineMesh.position.set(manifoldX, 0.24, (minFieldZ + maxFieldZ) * 0.5);
    pipeGroup.add(spineMesh);

    for (const f of stateRef.current.fields) {
      const fx = f.x_m + f.width_m * 0.5 - farmBounds.cx;
      const fz = f.y_m + f.length_m * 0.5 - farmBounds.cz;

      const soilMat = new THREE.MeshStandardMaterial({
        color: soilColorForMoisture(f.estimated_vwc ?? f.true_vwc),
        map: soilTex,
        roughness: 0.92,
      });
      const bed = new THREE.Mesh(new THREE.BoxGeometry(f.width_m, 0.36, f.length_m), soilMat);
      bed.position.set(fx, 0.18, fz);
      bed.castShadow = true;
      bed.receiveShadow = true;
      bed.userData = { kind: 'field', id: f.id };
      scene.add(bed);
      pickables.push(bed);

      const borderMat = new THREE.MeshBasicMaterial({
        color: STATUS_COLORS[getFieldStatusKey(f)] || '#22c55e',
      });
      const bThick = 0.32;
      const north = new THREE.Mesh(new THREE.BoxGeometry(f.width_m + bThick, 0.12, bThick), borderMat);
      north.position.set(fx, 0.39, fz - f.length_m * 0.5);
      const south = north.clone();
      south.position.z = fz + f.length_m * 0.5;
      const west = new THREE.Mesh(new THREE.BoxGeometry(bThick, 0.12, f.length_m + bThick), borderMat);
      west.position.set(fx - f.width_m * 0.5, 0.39, fz);
      const east = west.clone();
      east.position.x = fx + f.width_m * 0.5;
      scene.add(north, south, west, east);

      const pipeMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.45, roughness: 0.42 });
      const leftEdge = fx - f.width_m * 0.5;
      const rightEdge = fx + f.width_m * 0.5;
      const targetEdgeX =
        Math.abs(leftEdge - manifoldX) <= Math.abs(rightEdge - manifoldX) ? leftEdge : rightEdge;
      const pipeLen = Math.max(0.8, Math.abs(targetEdgeX - manifoldX));
      const branch = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.14, pipeLen, 8), pipeMat);
      branch.rotation.z = Math.PI / 2;
      branch.position.set((manifoldX + targetEdgeX) * 0.5, 0.22, fz);
      pipeGroup.add(branch);

      const spec = buildCropVisualSpec(f.crop_type);
      if (spec.hasWaterSheen) {
        const paddyWater = new THREE.Mesh(
          new THREE.PlaneGeometry(Math.max(1, f.width_m - 1.2), Math.max(1, f.length_m - 1.2)),
          new THREE.MeshStandardMaterial({
            color: 0x0ea5e9,
            transparent: true,
            opacity: 0.26,
            roughness: 0.1,
            metalness: 0.22,
          })
        );
        paddyWater.rotation.x = -Math.PI / 2;
        paddyWater.position.set(fx, 0.375, fz);
        scene.add(paddyWater);
      }

      const cropMat = new THREE.MeshStandardMaterial({
        color: spec.baseHealthyHex,
        roughness: 0.78,
        side: THREE.DoubleSide,
      });
      const accentMat = new THREE.MeshStandardMaterial({
        color: spec.accentHealthyHex,
        roughness: f.crop_type === 'tomato' ? 0.28 : 0.72,
      });

      const cols = Math.max(5, Math.floor((f.width_m - 2.4) / spec.colStep));
      const rows = Math.max(5, Math.floor((f.length_m - 2.4) / spec.rowStep));
      const plantCount = cols * rows;

      const cropMesh = new THREE.InstancedMesh(spec.baseGeo, cropMat, plantCount);
      cropMesh.castShadow = true;
      const accentMesh = new THREE.InstancedMesh(spec.accentGeo, accentMat, plantCount);
      accentMesh.castShadow = true;

      const dummy = new THREE.Object3D();
      const baseTransforms: Array<{ x: number; z: number; rot: number; scale: number }> = [];
      let pIdx = 0;
      let seed = f.name.length * 997;

      for (let c = 0; c < cols; c++) {
        for (let r = 0; r < rows; r++) {
          seed = (seed * 1664525 + 1013904223) >>> 0;
          const jx = ((seed % 100) / 100 - 0.5) * 0.22;
          seed = (seed * 1664525 + 1013904223) >>> 0;
          const jz = ((seed % 100) / 100 - 0.5) * 0.22;
          const px = fx - f.width_m * 0.5 + 1.5 + (c / Math.max(1, cols - 1)) * (f.width_m - 3.0) + jx;
          const pz = fz - f.length_m * 0.5 + 1.5 + (r / Math.max(1, rows - 1)) * (f.length_m - 3.0) + jz;
          const sc = 0.88 + (seed % 26) / 100;
          const rot = ((seed % 360) * Math.PI) / 180;

          dummy.position.set(px, 0.36, pz);
          dummy.rotation.set(0, rot, 0);
          dummy.scale.setScalar(sc);
          dummy.updateMatrix();
          cropMesh.setMatrixAt(pIdx, dummy.matrix);
          accentMesh.setMatrixAt(pIdx, dummy.matrix);

          baseTransforms.push({ x: px, z: pz, rot, scale: sc });
          pIdx++;
        }
      }
      cropMesh.instanceMatrix.needsUpdate = true;
      accentMesh.instanceMatrix.needsUpdate = true;
      scene.add(cropMesh, accentMesh);

      const cropTitle = CROP_LABELS[f.crop_type]?.label ?? f.crop_type;
      const vwcStr = f.estimated_vwc !== null ? `${(f.estimated_vwc * 100).toFixed(1)}% VWC` : 'REVIEW';
      const label = makeBadgeSprite(`${f.name.split('—')[0].trim()}`, `${cropTitle} · ${vwcStr}`);
      label.position.set(fx, 3.6, fz);
      labelGroup.add(label);

      fieldMeshes.set(f.id, {
        soilMat,
        borderMat,
        cropMat,
        accentMat,
        cropMesh,
        accentMesh,
        pipeMat,
        spec,
        baseTransforms,
      });
    }

    // 3. 3D Sprinklers + Coverage Discs + Parabolic Spray Droplets
    const coverageGroup = new THREE.Group();
    scene.add(coverageGroup);

    const sprinklerMap = new Map<
      string,
      {
        fieldId: string;
        headGroup: THREE.Group;
        capMat: THREE.MeshStandardMaterial;
        sprayPoints: THREE.Points;
        sprayVelocities: Float32Array;
        radius: number;
      }
    >();

    for (const sp of stateRef.current.sprinklers) {
      const sx = sp.x_m - farmBounds.cx;
      const sz = sp.y_m - farmBounds.cz;

      const riser = new THREE.Mesh(
        new THREE.CylinderGeometry(0.14, 0.2, 1.5, 10),
        new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.6, roughness: 0.35 })
      );
      riser.position.set(sx, 0.95, sz);
      riser.castShadow = true;
      riser.userData = { kind: 'sprinkler', id: sp.id };
      scene.add(riser);
      pickables.push(riser);

      const headGroup = new THREE.Group();
      headGroup.position.set(sx, 1.75, sz);
      const capMat = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.7, roughness: 0.25 });
      const arm = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.14, 0.14), capMat);
      const nozzle = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.22, 0.26, 10), capMat);
      headGroup.add(arm, nozzle);
      scene.add(headGroup);

      const covDisc = new THREE.Mesh(
        new THREE.RingGeometry(Math.max(0.5, sp.coverage_radius_m - 0.35), sp.coverage_radius_m, 40),
        new THREE.MeshBasicMaterial({ color: 0x0284c7, transparent: true, opacity: 0.28, side: THREE.DoubleSide })
      );
      covDisc.rotation.x = -Math.PI / 2;
      covDisc.position.set(sx, 0.4, sz);
      coverageGroup.add(covDisc);

      const dropCount = 90;
      const posArr = new Float32Array(dropCount * 3);
      const velArr = new Float32Array(dropCount * 3);
      for (let i = 0; i < dropCount; i++) {
        const ang = (i / dropCount) * Math.PI * 2;
        const speed = 3.5 + (i % 5) * 1.1;
        posArr[i * 3] = sx;
        posArr[i * 3 + 1] = 1.8;
        posArr[i * 3 + 2] = sz;
        velArr[i * 3] = Math.cos(ang) * speed;
        velArr[i * 3 + 1] = 3.9 + (i % 3) * 0.7;
        velArr[i * 3 + 2] = Math.sin(ang) * speed;
      }
      const sprayGeo = new THREE.BufferGeometry();
      sprayGeo.setAttribute('position', new THREE.BufferAttribute(posArr, 3));
      const sprayMat = new THREE.PointsMaterial({
        size: 0.58,
        map: dropletTex,
        transparent: true,
        depthWrite: false,
        color: 0x7dd3fc,
      });
      const sprayPoints = new THREE.Points(sprayGeo, sprayMat);
      sprayPoints.visible = false;
      scene.add(sprayPoints);

      sprinklerMap.set(sp.id, {
        fieldId: sp.field_id,
        headGroup,
        capMat,
        sprayPoints,
        sprayVelocities: velArr,
        radius: sp.coverage_radius_m,
      });
    }

    // 4. 3D Sensor Stakes + Solar Cap + Beacon
    const sensorMap = new Map<string, { beaconMat: THREE.MeshStandardMaterial }>();
    for (const s of stateRef.current.sensors) {
      const sx = s.x_m - farmBounds.cx;
      const sz = s.y_m - farmBounds.cz;
      const postH = s.sensor_type === 'soil_moisture' ? 1.65 : 2.45;

      const stake = new THREE.Mesh(
        new THREE.CylinderGeometry(0.1, 0.12, postH, 8),
        new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.5, roughness: 0.4 })
      );
      stake.position.set(sx, postH * 0.5 + 0.1, sz);
      stake.castShadow = true;
      stake.userData = { kind: 'sensor', id: s.id };
      scene.add(stake);
      pickables.push(stake);

      const solarCap = new THREE.Mesh(
        new THREE.BoxGeometry(0.62, 0.08, 0.46),
        new THREE.MeshStandardMaterial({ color: 0x1e3a8a, metalness: 0.6, roughness: 0.25 })
      );
      solarCap.position.set(sx, postH + 0.12, sz);
      solarCap.rotation.x = 0.35;
      scene.add(solarCap);

      const beaconMat = new THREE.MeshStandardMaterial({
        color: 0x16a34a,
        emissive: 0x000000,
        emissiveIntensity: 0.8,
      });
      const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.32, 12, 12), beaconMat);
      beacon.position.set(sx, postH + 0.46, sz);
      beacon.userData = { kind: 'sensor', id: s.id };
      scene.add(beacon);
      pickables.push(beacon);

      sensorMap.set(s.id, { beaconMat });
    }

    // 5. 3D Rain Streaks System
    const rainCount = 480;
    const rainPositions = new Float32Array(rainCount * 6);
    let rseed = 777;
    for (let i = 0; i < rainCount; i++) {
      rseed = (rseed * 1664525 + 1013904223) >>> 0;
      const rx = ((rseed % 1000) / 1000 - 0.5) * 140;
      rseed = (rseed * 1664525 + 1013904223) >>> 0;
      const ry = ((rseed % 1000) / 1000) * 32 + 2;
      rseed = (rseed * 1664525 + 1013904223) >>> 0;
      const rz = ((rseed % 1000) / 1000 - 0.5) * 110;
      rainPositions[i * 6] = rx;
      rainPositions[i * 6 + 1] = ry;
      rainPositions[i * 6 + 2] = rz;
      rainPositions[i * 6 + 3] = rx;
      rainPositions[i * 6 + 4] = ry - 1.4;
      rainPositions[i * 6 + 5] = rz;
    }
    const rainGeo = new THREE.BufferGeometry();
    rainGeo.setAttribute('position', new THREE.BufferAttribute(rainPositions, 3));
    const rainLines = new THREE.LineSegments(
      rainGeo,
      new THREE.LineBasicMaterial({ color: 0x93c5fd, transparent: true, opacity: 0.65 })
    );
    rainLines.visible = false;
    scene.add(rainLines);

    // Raycaster Click-to-Inspect
    const raycaster = new THREE.Raycaster();
    const pointerDown = { x: 0, y: 0 };
    const onPointerDown = (ev: PointerEvent) => {
      pointerDown.x = ev.clientX;
      pointerDown.y = ev.clientY;
    };
    const onPointerUp = (ev: PointerEvent) => {
      const dist = Math.hypot(ev.clientX - pointerDown.x, ev.clientY - pointerDown.y);
      if (dist > 6) return;
      const rect = renderer.domElement.getBoundingClientRect();
      const ndc = new THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      raycaster.setFromCamera(ndc, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (!hits.length) {
        setSelected(null);
        return;
      }
      const { kind, id } = hits[0].object.userData as { kind: string; id: string };
      const cur = stateRef.current;
      if (kind === 'field') {
        const item = cur.fields.find((x) => x.id === id);
        if (item) setSelected({ kind: 'field', item });
      } else if (kind === 'sensor') {
        const item = cur.sensors.find((x) => x.id === id);
        if (item) setSelected({ kind: 'sensor', item });
      } else if (kind === 'sprinkler') {
        const item = cur.sprinklers.find((x) => x.id === id);
        if (item) setSelected({ kind: 'sprinkler', item });
      }
    };
    renderer.domElement.addEventListener('pointerdown', onPointerDown);
    renderer.domElement.addEventListener('pointerup', onPointerUp);

    const ro = new ResizeObserver(() => {
      if (!container) return;
      const w = container.clientWidth;
      const h = container.clientHeight;
      if (w > 0 && h > 0) {
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h);
      }
    });
    ro.observe(container);

    let rafId = 0;
    let lastTime = performance.now();
    let elapsed = 0;
    let lastTankText = '';
    const tempDummy = new THREE.Object3D();

    const animate = (now: number) => {
      rafId = requestAnimationFrame(animate);
      const dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      elapsed += dt;

      const cur = stateRef.current;
      const ov = overlayRef.current;
      coverageGroup.visible = ov.showCoverage;
      pipeGroup.visible = ov.showPipes;
      labelGroup.visible = ov.showLabels;

      // Tank water column + badge
      const maxCap = Math.max(
        cur.tank.capacity_liters ?? 1000,
        cur.tank.physical_balance_liters + cur.tank.total_consumed_liters,
        1200
      );
      const ratio = Math.max(0.03, Math.min(1, cur.tank.physical_balance_liters / maxCap));
      waterColumn.scale.y = ratio;
      waterColumn.position.y = 2.55 + (4.9 * ratio) * 0.5;
      const tText = `Tank: ${cur.tank.physical_balance_liters.toFixed(0)} L`;
      if (tText !== lastTankText) {
        lastTankText = tText;
        const oldMat = tankLabel.material as THREE.SpriteMaterial;
        oldMat.map?.dispose();
        const fresh = makeBadgeSprite(tText);
        oldMat.map = (fresh.material as THREE.SpriteMaterial).map;
        oldMat.needsUpdate = true;
      }

      // Sky & Rain
      const raining = cur.weather.rainfall_mm > 0.05 || cur.weather.condition.includes('rain');
      const targetSky = raining ? 0x8ea1b2 : 0xcde2ef;
      if ((scene.background as THREE.Color).getHex() !== targetSky) {
        (scene.background as THREE.Color).setHex(targetSky);
        if (scene.fog) (scene.fog as THREE.Fog).color.setHex(targetSky);
      }
      rainLines.visible = raining;
      if (raining) {
        const attr = rainGeo.getAttribute('position') as THREE.BufferAttribute;
        for (let i = 0; i < rainCount; i++) {
          let y1 = attr.getY(i * 2) - dt * 28;
          if (y1 < 0.2) y1 = 34;
          attr.setY(i * 2, y1);
          attr.setY(i * 2 + 1, y1 - 1.4);
        }
        attr.needsUpdate = true;
      }

      // Update Fields, Botanical Crops (wind sway synced on both base & fruit/grain accent meshes)
      const windAmp = Math.min(0.11, 0.015 + cur.weather.wind_speed_ms * 0.009);
      for (const f of cur.fields) {
        const entry = fieldMeshes.get(f.id);
        if (!entry) continue;
        entry.soilMat.color.setHex(soilColorForMoisture(f.estimated_vwc ?? f.true_vwc));
        entry.borderMat.color.set(STATUS_COLORS[getFieldStatusKey(f)] || '#22c55e');
        entry.pipeMat.color.setHex(f.is_irrigating ? 0x38bdf8 : 0x475569);
        entry.pipeMat.emissive.setHex(f.is_irrigating ? 0x0284c7 : 0x000000);

        const stressed = f.water_status === 'Critical' || f.water_status === 'Water Required';
        entry.cropMat.color.setHex(stressed ? entry.spec.baseStressHex : entry.spec.baseHealthyHex);
        entry.accentMat.color.setHex(stressed ? entry.spec.accentStressHex : entry.spec.accentHealthyHex);

        for (let i = 0; i < entry.baseTransforms.length; i++) {
          const bt = entry.baseTransforms[i];
          const sway = Math.sin(elapsed * 2.1 + bt.x * 0.3 + bt.z * 0.25) * windAmp;
          tempDummy.position.set(bt.x, 0.36, bt.z);
          tempDummy.rotation.set(sway, bt.rot, sway * 0.6);
          tempDummy.scale.setScalar(bt.scale);
          tempDummy.updateMatrix();
          entry.cropMesh.setMatrixAt(i, tempDummy.matrix);
          entry.accentMesh.setMatrixAt(i, tempDummy.matrix);
        }
        entry.cropMesh.instanceMatrix.needsUpdate = true;
        entry.accentMesh.instanceMatrix.needsUpdate = true;
      }

      // Sprinklers & Spray Droplets
      const fieldById = new Map(cur.fields.map((f) => [f.id, f]));
      for (const sp of cur.sprinklers) {
        const sObj = sprinklerMap.get(sp.id);
        if (!sObj) continue;
        const pf = fieldById.get(sp.field_id);
        const active = Boolean(pf?.is_irrigating) || sp.operational_status === 'Active';
        sObj.capMat.color.setHex(active ? 0x0284c7 : 0x64748b);
        sObj.sprayPoints.visible = active;

        if (active) {
          sObj.headGroup.rotation.y += dt * 4.0;
          const attr = sObj.sprayPoints.geometry.getAttribute('position') as THREE.BufferAttribute;
          const sx = sp.x_m - farmBounds.cx;
          const sz = sp.y_m - farmBounds.cz;
          for (let i = 0; i < attr.count; i++) {
            let x = attr.getX(i) + sObj.sprayVelocities[i * 3] * dt;
            let y = attr.getY(i) + sObj.sprayVelocities[i * 3 + 1] * dt;
            let z = attr.getZ(i) + sObj.sprayVelocities[i * 3 + 2] * dt;
            sObj.sprayVelocities[i * 3 + 1] -= 9.8 * dt;
            if (y < 0.38 || Math.hypot(x - sx, z - sz) > sObj.radius) {
              const ang = sObj.headGroup.rotation.y + (i / attr.count) * Math.PI * 2;
              const spd = 3.2 + (i % 5) * 1.15;
              x = sx;
              y = 1.8;
              z = sz;
              sObj.sprayVelocities[i * 3] = Math.cos(ang) * spd;
              sObj.sprayVelocities[i * 3 + 1] = 3.9 + (i % 3) * 0.7;
              sObj.sprayVelocities[i * 3 + 2] = Math.sin(ang) * spd;
            }
            attr.setXYZ(i, x, y, z);
          }
          attr.needsUpdate = true;
        }
      }

      // Sensor Beacons
      for (const s of cur.sensors) {
        const sObj = sensorMap.get(s.id);
        if (!sObj) continue;
        const invalid = s.validity_status === 'Invalid' || s.validity_status === 'Offline';
        const degraded = s.validity_status === 'Degraded';
        if (invalid) {
          sObj.beaconMat.color.setHex(0xef4444);
          sObj.beaconMat.emissive.setHex(0xdc2626);
          sObj.beaconMat.emissiveIntensity = 0.6 + 0.6 * Math.abs(Math.sin(elapsed * 5.0));
        } else if (degraded) {
          sObj.beaconMat.color.setHex(0xf59e0b);
          sObj.beaconMat.emissive.setHex(0xd97706);
          sObj.beaconMat.emissiveIntensity = 0.5;
        } else {
          sObj.beaconMat.color.setHex(0x22c55e);
          sObj.beaconMat.emissive.setHex(0x000000);
        }
      }

      controls.update();
      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      renderer.domElement.removeEventListener('pointerdown', onPointerDown);
      renderer.domElement.removeEventListener('pointerup', onPointerUp);
      controls.dispose();
      soilTex.dispose();
      dropletTex.dispose();
      scene.traverse((obj) => {
        if ((obj as THREE.Mesh).geometry) (obj as THREE.Mesh).geometry.dispose();
        const mat = (obj as THREE.Mesh).material;
        if (Array.isArray(mat)) {
          mat.forEach((m) => {
            if ((m as THREE.SpriteMaterial).map) (m as THREE.SpriteMaterial).map?.dispose();
            m.dispose();
          });
        } else if (mat) {
          if ((mat as THREE.SpriteMaterial).map) (mat as THREE.SpriteMaterial).map?.dispose();
          mat.dispose();
        }
      });
      renderer.dispose();
    };
  }, [layoutKey, farmBounds, tankOrigX, tankOrigY]);

  function switchCamera(preset: CameraPreset) {
    setCameraPreset(preset);
    cameraMoveRef.current?.(preset);
  }

  const liveSelected = useMemo(() => {
    if (!selected) return null;
    if (selected.kind === 'field') {
      const f = state.fields.find((x) => x.id === selected.item.id);
      return f ? { kind: 'field' as const, item: f } : null;
    }
    if (selected.kind === 'sensor') {
      const s = state.sensors.find((x) => x.id === selected.item.id);
      return s ? { kind: 'sensor' as const, item: s } : null;
    }
    const sp = state.sprinklers.find((x) => x.id === selected.item.id);
    return sp ? { kind: 'sprinkler' as const, item: sp } : null;
  }, [selected, state]);

  const presentCrops = useMemo(() => {
    const seen = new Set<string>();
    return state.fields
      .map((f) => f.crop_type)
      .filter((ct) => {
        if (seen.has(ct)) return false;
        seen.add(ct);
        return true;
      });
  }, [state.fields]);

  return (
    <div className="w-full min-w-0 space-y-3 overflow-x-hidden">
      {/* Toolbar */}
      <div className="flex w-full min-w-0 flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          {Object.entries(STATUS_COLORS).map(([label, hex]) => (
            <span key={label} className="flex items-center gap-1 whitespace-nowrap">
              <span className="h-2.5 w-2.5 rounded-sm shrink-0" style={{ backgroundColor: hex }} />
              {label}
            </span>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {(['iso', 'top', 'tank'] as CameraPreset[]).map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => switchCamera(p)}
              className={`rounded border px-2 py-1 text-[11px] font-medium whitespace-nowrap ${
                cameraPreset === p
                  ? 'border-agri-600 bg-agri-600 text-white'
                  : 'border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-muted)]'
              }`}
            >
              {p === 'iso' ? 'Isometric' : p === 'top' ? 'Top-Down' : 'Tank & Pump'}
            </button>
          ))}

          <div className="flex items-center rounded border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
            <button
              type="button"
              aria-label="Zoom in 3D view"
              title="Zoom In"
              onClick={() => zoomStepRef.current?.(0.76)}
              className="px-2 py-1 hover:bg-[var(--surface-muted)] border-r border-[var(--border)]"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label="Zoom out 3D view"
              title="Zoom Out"
              onClick={() => zoomStepRef.current?.(1.3)}
              className="px-2 py-1 hover:bg-[var(--surface-muted)] border-r border-[var(--border)]"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label="Reset 3D camera"
              title="Reset Camera"
              onClick={() => switchCamera(cameraPreset)}
              className="px-2 py-1 hover:bg-[var(--surface-muted)]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowCoverage((v) => !v)}
            className="rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-1 text-[11px] whitespace-nowrap hover:bg-[var(--surface-muted)]"
          >
            {showCoverage ? 'Hide' : 'Show'} Coverage
          </button>
          <button
            type="button"
            onClick={() => setShowPipes((v) => !v)}
            className="rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-1 text-[11px] whitespace-nowrap hover:bg-[var(--surface-muted)]"
          >
            {showPipes ? 'Hide' : 'Show'} Pipes
          </button>
          <button
            type="button"
            onClick={() => setShowLabels((v) => !v)}
            className="rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-1 text-[11px] whitespace-nowrap hover:bg-[var(--surface-muted)]"
          >
            {showLabels ? 'Hide' : 'Show'} Labels
          </button>
        </div>
      </div>

      {/* 3D Canvas + Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-3 min-w-0">
        <div className="lg:col-span-3 panel min-w-0 overflow-hidden h-[360px] sm:h-[460px] lg:h-[520px] w-full relative">
          <div ref={mountRef} className="h-full w-full" />
        </div>

        <div className="panel min-w-0 p-4 space-y-3 text-xs overflow-y-auto max-h-[420px] lg:max-h-[520px]">
          <div className="border-b border-[var(--border)] pb-2 font-semibold">
            Digital Twin Inspector
          </div>

          <div className="panel-muted p-2.5 space-y-1">
            <div className="font-medium">Tank &amp; Weather</div>
            <div>Physical Tank: <strong>{state.tank.physical_balance_liters.toFixed(1)} L</strong></div>
            <div>Reserved: <strong>{state.tank.reserved_balance_liters.toFixed(1)} L</strong></div>
            <div>Available: <strong>{state.tank.available_unreserved_liters.toFixed(1)} L</strong></div>
            <div>
              Weather: <strong className="capitalize">{state.weather.condition.replace('_', ' ')}</strong> (
              {state.weather.temperature_c}°C, {state.weather.rainfall_mm} mm, {state.weather.wind_speed_ms} m/s)
            </div>
          </div>

          {presentCrops.length > 0 && (
            <div className="panel-muted p-2.5 space-y-1.5">
              <div className="font-medium">Active Crop Species</div>
              {presentCrops.map((ct) => {
                const info = CROP_LABELS[ct] ?? { label: ct, swatch: '#22c55e', desc: '' };
                return (
                  <div key={ct} className="flex items-start gap-2">
                    <span
                      className="mt-0.5 h-2.5 w-2.5 rounded-full border border-slate-500/40 shrink-0"
                      style={{ backgroundColor: info.swatch }}
                    />
                    <div className="leading-tight">
                      <span className="font-medium">{info.label}</span>
                      {info.desc && <span className="text-[11px] text-[var(--text-muted)]"> — {info.desc}</span>}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {liveSelected?.kind === 'field' && (
            <div className="space-y-1.5">
              <div className="font-semibold text-agri-600">{liveSelected.item.name}</div>
              <div>Crop / Soil: {CROP_LABELS[liveSelected.item.crop_type]?.label ?? liveSelected.item.crop_type} / {liveSelected.item.soil_type}</div>
              <div>Water Status: <strong>{liveSelected.item.water_status}</strong></div>
              <div>
                Estimated VWC:{' '}
                <strong>
                  {liveSelected.item.estimated_vwc !== null
                    ? `${(liveSelected.item.estimated_vwc * 100).toFixed(2)}%`
                    : 'Withheld (Invalid Sensor)'}
                </strong>
              </div>
              <div>Reserved: {liveSelected.item.reserved_liters.toFixed(1)} L</div>
              <div>
                Consumed: {liveSelected.item.consumed_liters.toFixed(1)} L ({liveSelected.item.irrigation_events} cycles)
              </div>
              {liveSelected.item.is_frozen && (
                <div className="text-sky-600 font-medium">Irrigation schedule frozen due to rainfall/reallocation.</div>
              )}
            </div>
          )}

          {liveSelected?.kind === 'sensor' && (
            <div className="space-y-1.5">
              <div className="font-semibold text-amber-600">Sensor {liveSelected.item.name}</div>
              <div>Type: {liveSelected.item.sensor_type}</div>
              <div>Latest: <strong>{liveSelected.item.latest_reading ?? 'MISSING'} {liveSelected.item.unit}</strong></div>
              <div>Validity: <strong>{liveSelected.item.validity_status}</strong></div>
              <div>Reliability: <strong>{liveSelected.item.reliability_score}/100</strong></div>
            </div>
          )}

          {liveSelected?.kind === 'sprinkler' && (
            <div className="space-y-1.5">
              <div className="font-semibold text-sky-600">Sprinkler {liveSelected.item.name}</div>
              <div>Status: <strong>{liveSelected.item.operational_status}</strong></div>
              <div>Flow Rate: {liveSelected.item.flow_rate_l_min} L/min</div>
              <div>Radius: {liveSelected.item.coverage_radius_m} m</div>
              <div>Efficiency: {(liveSelected.item.efficiency * 100).toFixed(0)}%</div>
            </div>
          )}

          {!liveSelected && (
            <div className="text-[var(--text-muted)]">
              Drag to orbit, scroll or use +/- buttons to zoom, and click any field bed, sensor stake, or sprinkler riser to inspect live state.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
