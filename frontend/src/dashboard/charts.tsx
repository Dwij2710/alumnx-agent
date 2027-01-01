import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { Rating } from '../api'
import { Face, RATINGS } from '../Rating'
import { percent, whole } from './data'

export type Series = { name: string; color: string; values: number[] }

/** Round steps for the scale: 1, 2 or 5 times a power of ten. */
function scale(max: number) {
  if (max <= 0) return { top: 1, ticks: [0] }
  const rough = max / 4
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough)!
  const count = Math.ceil(max / step - 1e-9)
  return { top: count * step, ticks: Array.from({ length: count + 1 }, (_, i) => i * step) }
}

/** A column with a rounded top and a flat base. */
const column = (x: number, y: number, w: number, h: number, round: boolean) => {
  const r = round ? Math.min(4, w / 2, h) : 0
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`
}

export function Columns({ title, labels, longLabels, series, format, axis = format }: { title: string; labels: string[]; longLabels: string[]; series: Series[]; format: (n: number) => string; axis?: (n: number) => string }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(520)
  const [active, setActive] = useState<number | null>(null)
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(240, entry.contentRect.width)))
    if (box.current) watch.observe(box.current)
    return () => watch.disconnect()
  }, [])

  const totals = labels.map((_, i) => series.reduce((sum, s) => sum + s.values[i], 0))
  const { top, ticks } = scale(Math.max(...totals))
  const [height, left, base, head] = [210, 54, 182, 10]
  const slot = (width - left - 6) / labels.length
  const bar = Math.min(24, Math.max(2, slot * 0.62))
  const y = (value: number) => base - (value / top) * (base - head)
  const every = Math.ceil(labels.length / Math.max(2, Math.floor((width - left) / 66)))
  const pick = (event: PointerEvent<SVGSVGElement>) => {
    const x = event.clientX - event.currentTarget.getBoundingClientRect().left - left
    setActive(Math.min(labels.length - 1, Math.max(0, Math.floor(x / slot))))
  }
  const move = (event: KeyboardEvent) => {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    event.preventDefault()
    setActive((old) => Math.min(labels.length - 1, Math.max(0, (old ?? (step > 0 ? -1 : labels.length)) + step)))
  }
  const middle = active === null ? 0 : left + slot * (active + 0.5)

  return (
    <div className="columns" ref={box}>
      {series.length > 1 && <p className="legend">{series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</p>}
      <div className="plot">
        <svg width={width} height={height} role="img" aria-label={`${title}. Use the left and right arrow keys to read each value.`} tabIndex={0} onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setActive(null)} onKeyDown={move} onBlur={() => setActive(null)}>
          {ticks.map((t) => (
            <g key={t}><line x1={left} x2={width} y1={y(t)} y2={y(t)} className="grid" /><text x={left - 8} y={y(t) + 4} textAnchor="end">{axis(t)}</text></g>
          ))}
          {active !== null && <line x1={middle} x2={middle} y1={head} y2={base} className="cross" />}
          {labels.map((label, i) => {
            const x = left + slot * i + (slot - bar) / 2
            let sum = 0
            const last = series.findLastIndex((s) => s.values[i] > 0)
            return (
              <g key={label + i} opacity={active === null || active === i ? 1 : 0.45}>
                {series.map((s, n) => {
                  const from = y(sum)
                  sum += s.values[i]
                  const size = from - y(sum) - (n < last ? 2 : 0) // a 2px gap between the parts of a stack
                  return s.values[i] > 0 ? <path key={s.name} d={column(x, y(sum) + (n < last ? 2 : 0), bar, Math.max(1, size), n === last)} fill={s.color} /> : null
                })}
                {i % every === 0 && <text x={left + slot * (i + 0.5)} y={base + 19} textAnchor="middle">{label}</text>}
              </g>
            )
          })}
        </svg>
        {active !== null && (
          <div className="tip" role="status" style={{ left: Math.min(Math.max(middle, 84), width - 84) }}>
            <small>{longLabels[active]}</small>
            {series.map((s) => <p key={s.name}><i style={{ background: s.color }} /><b>{format(s.values[active])}</b>{series.length > 1 && s.name}</p>)}
          </div>
        )}
      </div>
      <details>
        <summary>View as table</summary>
        <div className="scroll"><table><thead><tr><th>Time</th>{series.map((s) => <th key={s.name} className="num">{s.name}</th>)}</tr></thead>
          <tbody>{labels.map((_, i) => totals[i] > 0 && <tr key={i}><td>{longLabels[i]}</td>{series.map((s) => <td key={s.name} className="num">{format(s.values[i])}</td>)}</tr>)}</tbody></table></div>
      </details>
    </div>
  )
}

export function Bars({ rows }: { rows: { name: string; count: number }[] }) {
  const most = Math.max(...rows.map((r) => r.count), 1)
  const all = rows.reduce((sum, r) => sum + r.count, 0)
  return (
    <ul className="bars">
      {rows.map((r) => (
        <li key={r.name} title={`${r.name}: ${whole(r.count)} of ${whole(all)} questions, ${percent(r.count / all)}`}>
          <span>{r.name}</span>
          <div><i style={{ width: `${(r.count / most) * 100}%` }} /><b>{whole(r.count)}</b></div>
        </li>
      ))}
    </ul>
  )
}

export const FEELING: Record<Rating, { color: string; ink: string }> = {
  happy: { color: '#0aac23', ink: '#191919' },
  neutral: { color: '#8b909c', ink: '#191919' },
  not_happy: { color: '#dc3c3d', ink: '#ffffff' },
}

export function SplitBar({ name, note, counts }: { name: string; note: string; counts: Record<Rating, number> }) {
  const all = counts.happy + counts.neutral + counts.not_happy
  const parts = RATINGS.filter((r) => counts[r.value] > 0)
  return (
    <div className="split">
      <p><b>{name}</b><span>{note}</span></p>
      {all > 0 ? (
        <div role="img" aria-label={parts.map((r) => `${r.name}: ${counts[r.value]}, ${percent(counts[r.value] / all)}`).join('. ')}>
          {parts.map((r) => {
            const share = counts[r.value] / all
            return <i key={r.value} title={`${r.name}: ${whole(counts[r.value])} (${percent(share)})`} style={{ flexGrow: counts[r.value], background: FEELING[r.value].color, color: FEELING[r.value].ink }}>{share >= 0.12 && percent(share)}</i>
          })}
        </div>
      ) : <em>None in this period</em>}
    </div>
  )
}

export const FeelingLegend = () => (
  <p className="legend">{RATINGS.map((r) => <span key={r.value}><i style={{ background: FEELING[r.value].color }} /><Face rating={r.value} size={16} />{r.name}</span>)}</p>
)
