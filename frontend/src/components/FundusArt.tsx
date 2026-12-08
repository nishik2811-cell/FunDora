// Procedural illustration of a right-eye fundus photograph (an illustration, never a patient image).
// Anatomy: optic disc nasal (right), macula ~2.5 disc diameters temporal, superior/inferior temporal arcades curving
// around a vessel-free fovea, shorter nasal vessels, paired arteries (thinner, brighter) and veins (wider, darker),
// tapering bifurcations. Deterministic: a seeded PRNG gives the same drawing on every render.
import { useMemo } from 'react'

const W = 400
const C = { x: 200, y: 200, r: 182 }        // camera field
const DISC = { x: 292, y: 196, r: 21 }
const FOVEA = { x: 178, y: 206 }

function rng(seed: number) {
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

type Seg = { d: string; w: number; kind: 'a' | 'v' }

/** Grow one vessel as a smooth polyline; `bend` steers it (radians per step), children branch off at intervals. */
function grow(out: Seg[], r: () => number, kind: 'a' | 'v', x: number, y: number, ang: number, w: number,
  steps: number, bend: number, depth: number) {
  const pts: [number, number][] = [[x, y]]
  let a = ang
  for (let i = 0; i < steps; i++) {
    const step = 7 + r() * 3
    a += bend + (r() - 0.5) * 0.16
    x += Math.cos(a) * step; y += Math.sin(a) * step
    // Vessels end at the edge of the foveal avascular zone and at the camera field edge.
    if (Math.hypot(x - FOVEA.x, y - FOVEA.y) < 34 || Math.hypot(x - C.x, y - C.y) > C.r - 4) break
    pts.push([x, y])
    if (depth > 0 && i > 2 && r() < 0.17) {
      const side = r() < 0.5 ? -1 : 1
      grow(out, r, kind, x, y, a + side * (0.45 + r() * 0.5), w * 0.62, Math.round(steps * (0.35 + r() * 0.3)),
        bend * 0.4 + side * 0.03, depth - 1)
      w *= 0.86
    }
  }
  if (pts.length < 2) return
  let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`
  for (let i = 1; i < pts.length - 1; i++) {
    const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2
    d += ` Q${pts[i][0].toFixed(1)} ${pts[i][1].toFixed(1)} ${mx.toFixed(1)} ${my.toFixed(1)}`
  }
  out.push({ d, w: Math.max(w, 0.6), kind })
}

function vessels(): Seg[] {
  const r = rng(7)
  const out: Seg[] = []
  // [initial angle, bend per step, steps, width] for each trunk, as vein/artery pairs leaving the disc.
  const trunks: [number, number, number, number][] = [
    [-2.2, -0.055, 30, 4.4],   // superior temporal arcade (up-left, curving down around the macula)
    [2.2, 0.055, 30, 4.4],     // inferior temporal arcade
    [-1.05, 0.02, 15, 3.0],    // superior nasal
    [1.05, -0.02, 15, 3.0],    // inferior nasal
    [-2.95, -0.012, 7, 1.5],   // small macular branches (stop at the foveal avascular zone)
    [2.98, 0.012, 7, 1.5],
  ]
  for (const [a, b, s, w] of trunks) {
    grow(out, r, 'v', DISC.x + Math.cos(a) * 4, DISC.y + Math.sin(a) * 4, a, w, s, b, 3)
    grow(out, r, 'a', DISC.x + Math.cos(a + 0.18) * 6, DISC.y + Math.sin(a + 0.18) * 6, a + 0.12, w * 0.72, s, b * 1.05, 3)
  }
  return out.sort((p, q) => q.w - p.w)
}

export function FundusArt({ className = '' }: { className?: string }) {
  const segs = useMemo(vessels, [])
  return (
    <svg viewBox={`0 0 ${W} ${W}`} className={className} role="img" aria-label="Illustration of a retinal fundus photograph">
      <defs>
        <radialGradient id="fa-bg" cx="0.56" cy="0.5" r="0.58">
          <stop offset="0" stopColor="#e88a4a" />
          <stop offset="0.45" stopColor="#d4642f" />
          <stop offset="0.8" stopColor="#a8401c" />
          <stop offset="1" stopColor="#5e1f0c" />
        </radialGradient>
        <radialGradient id="fa-mac" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#5a1a08" stopOpacity="0.55" />
          <stop offset="0.35" stopColor="#7a2810" stopOpacity="0.35" />
          <stop offset="1" stopColor="#7a2810" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="fa-disc" cx="0.55" cy="0.48" r="0.55">
          <stop offset="0" stopColor="#fff6dc" />
          <stop offset="0.38" stopColor="#fbe1a6" />
          <stop offset="0.8" stopColor="#f0b670" />
          <stop offset="1" stopColor="#d9884a" />
        </radialGradient>
        <radialGradient id="fa-glow" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#ffd9a0" stopOpacity="0.55" />
          <stop offset="1" stopColor="#ffd9a0" stopOpacity="0" />
        </radialGradient>
        <filter id="fa-choroid" x="0" y="0" width="100%" height="100%">
          <feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="3" seed="3" />
          <feColorMatrix values="0 0 0 0 0.35  0 0 0 0 0.08  0 0 0 0 0.02  0 0 0 0.9 -0.32" />
        </filter>
        <filter id="fa-soft"><feGaussianBlur stdDeviation="0.35" /></filter>
        <clipPath id="fa-field"><circle cx={C.x} cy={C.y} r={C.r} /></clipPath>
        <radialGradient id="fa-vig" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0.82" stopColor="#000" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity="0.55" />
        </radialGradient>
      </defs>
      <g clipPath="url(#fa-field)">
        <circle cx={C.x} cy={C.y} r={C.r} fill="url(#fa-bg)" />
        <rect width={W} height={W} filter="url(#fa-choroid)" opacity="0.55" />
        <circle cx={FOVEA.x} cy={FOVEA.y} r="58" fill="url(#fa-mac)" />
        <circle cx={FOVEA.x} cy={FOVEA.y} r="2.2" fill="#ffd2a0" opacity="0.7" />
        <circle cx={DISC.x} cy={DISC.y} r={DISC.r * 2.1} fill="url(#fa-glow)" />
        <g filter="url(#fa-soft)" strokeLinecap="round" fill="none">
          {segs.map((s, i) => (
            <path key={i} d={s.d} strokeWidth={s.w} stroke={s.kind === 'v' ? '#6b130b' : '#9c2414'} opacity={s.kind === 'v' ? 0.9 : 0.85} />
          ))}
          {/* Light reflex along the larger arteries */}
          {segs.filter((s) => s.kind === 'a' && s.w > 2).map((s, i) => (
            <path key={`r${i}`} d={s.d} strokeWidth={s.w * 0.28} stroke="#f2a47a" opacity="0.55" />
          ))}
        </g>
        <circle cx={DISC.x} cy={DISC.y} r={DISC.r} fill="url(#fa-disc)" />
        <ellipse cx={DISC.x + 2} cy={DISC.y - 1} rx={DISC.r * 0.42} ry={DISC.r * 0.5} fill="#fffaf0" opacity="0.85" />
        <circle cx={C.x} cy={C.y} r={C.r} fill="url(#fa-vig)" />
      </g>
    </svg>
  )
}
