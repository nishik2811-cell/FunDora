// Fundus image viewer: overlay (adjustable heatmap opacity), side-by-side, or original only.
// Zoom (wheel, buttons, +/- keys) and drag-to-pan are shared by both panes in side-by-side mode.
import { Columns2, Layers, Maximize, Minus, Plus, ScanEye } from 'lucide-react'
import { useCallback, useRef, useState, type PointerEvent, type WheelEvent } from 'react'

type Mode = 'overlay' | 'split' | 'original'

export function FundusViewer({ original, cam, alt, camNote, camTarget }: { original: string; cam: string | null; alt: string; camNote?: string | null; camTarget?: string | null }) {
  const [mode, setMode] = useState<Mode>(cam ? 'overlay' : 'original')
  const [opacity, setOpacity] = useState(0.6)
  const [view, setView] = useState({ z: 1, x: 0, y: 0 })
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null)

  const zoom = useCallback((f: number) => setView((v) => {
    const z = Math.min(8, Math.max(1, v.z * f))
    return z === 1 ? { z, x: 0, y: 0 } : { ...v, z }
  }), [])
  const onWheel = (e: WheelEvent) => { if (e.ctrlKey || e.metaKey || view.z > 1 || e.deltaY < 0) { e.preventDefault(); zoom(e.deltaY < 0 ? 1.2 : 1 / 1.2) } }
  const onDown = (e: PointerEvent) => { if (view.z > 1) { (e.target as Element).setPointerCapture(e.pointerId); drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y } } }
  const onMove = (e: PointerEvent) => {
    const d = drag.current
    if (d) setView((v) => ({ ...v, x: d.vx + (e.clientX - d.x) / v.z, y: d.vy + (e.clientY - d.y) / v.z }))
  }
  const onUp = () => { drag.current = null }
  const tf = { transform: `scale(${view.z}) translate(${view.x}px, ${view.y}px)` }

  const pane = (layers: 'orig' | 'cam' | 'both', label?: string) => (
    <div className="relative flex-1 aspect-square overflow-hidden rounded-md bg-pane select-none touch-none"
      onWheel={onWheel} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
      style={{ cursor: view.z > 1 ? (drag.current ? 'grabbing' : 'grab') : 'zoom-in' }}
      onDoubleClick={() => zoom(view.z > 1 ? 0 : 2)}>
      <div className="absolute inset-0 origin-center will-change-transform" style={tf}>
        {layers !== 'cam' && <img src={original} alt={alt} draggable={false} className="absolute inset-0 size-full object-contain" />}
        {layers === 'cam' && <img src={original} alt="" draggable={false} className="absolute inset-0 size-full object-contain opacity-35 grayscale" />}
        {layers !== 'orig' && cam && (
          <img src={cam} alt="Model attention heatmap" draggable={false} className="absolute inset-0 size-full object-contain mix-blend-screen"
            style={{ opacity: layers === 'cam' ? 1 : opacity }} />
        )}
      </div>
      {label && <span className="absolute left-3 top-3 text-micro text-pane-ink bg-pane/80 px-2 py-0.5 rounded-sm">{label}</span>}
    </div>
  )

  const modes: { id: Mode; label: string; icon: typeof Layers; disabled?: boolean }[] = [
    { id: 'overlay', label: 'Overlay', icon: Layers, disabled: !cam },
    { id: 'split', label: 'Side by side', icon: Columns2, disabled: !cam },
    { id: 'original', label: 'Original', icon: ScanEye },
  ]

  return (
    <div className="bg-pane rounded-md p-3 text-pane-ink"
      tabIndex={0} aria-label="Image viewer. Plus and minus keys zoom, zero resets."
      onKeyDown={(e) => {
        if (e.key === '+' || e.key === '=') zoom(1.25)
        else if (e.key === '-') zoom(0.8)
        else if (e.key === '0') setView({ z: 1, x: 0, y: 0 })
      }}>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div role="radiogroup" aria-label="View" className="inline-flex rounded-sm bg-pane-2 p-0.5">
          {modes.map((m) => (
            <button key={m.id} role="radio" aria-checked={mode === m.id} disabled={m.disabled} onClick={() => setMode(m.id)}
              className={`inline-flex items-center gap-1.5 h-8 px-3 rounded-[2px] text-small transition-colors disabled:opacity-35 disabled:cursor-not-allowed ${mode === m.id ? 'bg-pane-ink text-pane font-semibold' : 'hover:text-white'}`}>
              <m.icon className="size-4" aria-hidden />{m.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1">
          <button className="size-8 grid place-items-center rounded-sm hover:bg-pane-2" onClick={() => zoom(0.8)} aria-label="Zoom out"><Minus className="size-4" /></button>
          <span className="w-12 text-center text-small" aria-live="polite">{Math.round(view.z * 100)}%</span>
          <button className="size-8 grid place-items-center rounded-sm hover:bg-pane-2" onClick={() => zoom(1.25)} aria-label="Zoom in"><Plus className="size-4" /></button>
          <button className="size-8 grid place-items-center rounded-sm hover:bg-pane-2" onClick={() => setView({ z: 1, x: 0, y: 0 })} aria-label="Reset zoom"><Maximize className="size-4" /></button>
        </div>
      </div>

      {mode === 'split' ? (
        <div className="flex flex-col sm:flex-row gap-2">{pane('orig', 'Original')}{pane('cam', 'Model attention')}</div>
      ) : (
        pane(mode === 'overlay' ? 'both' : 'orig')
      )}

      <div className="mt-3 min-h-8 flex flex-wrap items-center gap-x-5 gap-y-2 text-small">
        {mode === 'overlay' && cam && (
          <label className="flex items-center gap-3">
            <span>Heatmap</span>
            <input type="range" min={0} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(+e.target.value)}
              className="w-36 accent-[#f2a65a]" aria-valuetext={`${Math.round(opacity * 100)}% opacity`} />
            <span className="w-10">{Math.round(opacity * 100)}%</span>
          </label>
        )}
        {cam && mode !== 'original' && (
          <span className="flex items-center gap-2 text-micro">
            <span className="h-2 w-20 rounded-full" style={{ background: 'linear-gradient(90deg,#000004,#56106e,#bb3754,#f98e09,#fcffa4)' }} aria-hidden />
            low → high influence on the model’s {camTarget ?? 'predicted'} score
          </span>
        )}
        {!cam && <span className="text-micro">{camNote ?? 'No heatmap for this image.'}</span>}
      </div>
    </div>
  )
}
