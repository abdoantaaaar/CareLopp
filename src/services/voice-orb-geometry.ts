import type { AssistantStatus } from '../types';

type Point = [number, number, number];
export interface OrbFace { id: number; path: string; color: string; depth: number }
export const VOICE_ORB_SPEEDS: Record<AssistantStatus, number> = {
  idle: 0.65, listening: 0, processing: 1, speaking: 1.3, error: 0.2, success: 0.65,
};
const SEGMENTS = 96;
const normalize = ([x, y, z]: Point): Point => {
  const length = Math.hypot(x, y, z) || 1;
  return [x / length, y / length, z / length];
};
const cross = (a: Point, b: Point): Point => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const subtract = (a: Point, b: Point): Point => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const curve = (t: number): Point => {
  const radius = 55 + 13 * Math.cos(3 * t);
  return [radius * Math.cos(2 * t), radius * Math.sin(2 * t), 29 * Math.sin(3 * t)];
};

// Original parametric ribbon, not extracted or reconstructed Sketchfab data.
// Geometry is prepared once; frames only rotate/project the 96 faces.
const mesh = Array.from({ length: SEGMENTS }, (_, id) => {
  const edges = [id, id + 1].map((index) => {
    const t = index / SEGMENTS * Math.PI * 2;
    const center = curve(t);
    const tangent = normalize(subtract(curve(t + 0.001), curve(t - 0.001)));
    const side = normalize(cross(tangent, normalize(center)));
    const radial = normalize(cross(side, tangent));
    const twist = 0.8 + 0.4 * Math.sin(3 * t);
    const across = radial.map((value, axis) => value * Math.cos(twist) + side[axis] * Math.sin(twist)) as Point;
    const width = 10 + 3 * Math.sin(3 * t + 0.6);
    return [-1, 1].map((sign) => center.map((value, axis) => value + sign * width * across[axis]) as Point);
  });
  const vertices = [edges[0][0], edges[0][1], edges[1][1], edges[1][0]];
  const normal = normalize(cross(subtract(vertices[1], vertices[0]), subtract(vertices[3], vertices[0])));
  return { id, vertices, normal };
});

function rotate([x, y, z]: Point, phase: number): Point {
  const tilt = 0.62 + Math.sin(phase * 0.7) * 0.22;
  const yaw = phase + 0.45;
  const cy = Math.cos(yaw), sy = Math.sin(yaw), ct = Math.cos(tilt), st = Math.sin(tilt);
  const rx = x * cy + z * sy;
  const rz = z * cy - x * sy;
  return [rx, y * ct - rz * st, y * st + rz * ct];
}

/** Deterministic presentation data only: no requests, assets or clinical inputs. */
export function createVoiceOrbFrame(phase: number): OrbFace[] {
  const angle = Number.isFinite(phase) ? phase : 0;
  return mesh.map(({ id, vertices, normal }) => {
    const points = vertices.map((point) => rotate(point, angle));
    const n = rotate(normal, angle);
    const light = Math.abs(n[0] * -0.35 + n[1] * -0.55 + n[2] * 0.76);
    const specular = Math.pow(light, 12);
    const base = [32, 139, 190], glow = [175, 248, 255];
    const color = base.map((channel, axis) => Math.round(Math.min(255, channel + (glow[axis] - channel) * light + 75 * specular)));
    const projected = points.map(([x, y, z]) => {
      const perspective = 340 / (340 - z);
      return `${(130 + x * perspective).toFixed(2)},${(130 + y * perspective).toFixed(2)}`;
    });
    return { id, path: `M${projected.join('L')}Z`, color: `rgb(${color.join(',')})`, depth: points.reduce((sum, point) => sum + point[2], 0) / 4 };
  }).sort((a, b) => a.depth - b.depth);
}

export function advanceVoiceOrb(phase: number, elapsedMs: number, state: AssistantStatus): number {
  const elapsed = Math.max(0, Math.min(elapsedMs, 100));
  return (phase + elapsed / 1000 * (VOICE_ORB_SPEEDS[state] ?? 0) * 0.5) % (Math.PI * 2);
}
