const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()

export const clock = (time: Date) => time.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }).toUpperCase()

export function dayName(time: Date) {
  const ago = Math.round((day(new Date()) - day(time)) / 86_400_000)
  if (ago <= 0) return 'Today'
  return ago === 1 ? 'Yesterday' : time.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

export const listTime = (time: Date) => (dayName(time) === 'Today' ? clock(time) : dayName(time))
