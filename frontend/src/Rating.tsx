import { useState } from 'react'
import type { Rating } from './api'

export const RATINGS: { value: Rating; name: string }[] = [
  { value: 'happy', name: 'Happy' },
  { value: 'neutral', name: 'Neutral' },
  { value: 'not_happy', name: 'Not happy' },
]
const MOUTH: Record<Rating, string> = { happy: 'M8 14.2c1 1.5 2.4 2.200 4 2.200s3-.7 4-2.200', neutral: 'M8.500 15.300h7', not_happy: 'M8 16.400c1-1.500 2.400-2.200 4-2.200s3 .7 4 2.200' }

export const Face = ({ rating, size = 20 }: { rating: Rating; size?: number }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
    <circle cx="12" cy="12" r="9.2" /><path d={MOUTH[rating]} /><path d="M9 9.400v.4M15 9.400v.4" strokeWidth="2.400" />
  </svg>
)

export function RatingButtons({ rating, onRate }: { rating: Rating | null; onRate: (rating: Rating) => Promise<void> }) {
  const [failed, setFailed] = useState(false)
  const choose = (value: Rating) => {
    setFailed(false)
    onRate(value).catch(() => setFailed(true))
  }
  return (
    <div className="rate" role="group" aria-label="How was this reply?">
      {RATINGS.map(({ value, name }) => (
        <button key={value} type="button" className={value} aria-pressed={rating === value} aria-label={name} title={name} onClick={() => choose(value)}>
          <Face rating={value} />{rating === value && <span>{name}</span>}
        </button>
      ))}
      {failed && <em role="alert">Not saved. Try again.</em>}
    </div>
  )
}
