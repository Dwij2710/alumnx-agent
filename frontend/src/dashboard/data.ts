import { call, type Rating } from '../api'

export type Source = 'human' | 'ai'
export type Totals = { conversations: number; questions: number; tokens: number; cost: number; happy: number | null }
export type Slot = { slot: string; input: number; output: number; cost: number }
export type Stage = { stage: string; model: string; calls: number; input: number; cached: number; output: number; thinking: number; cost: number }
export type ChatRow = { id: string; title: string; updated_at: string; questions: number; input: number; output: number; cost: number; rating: Rating | null; source: Source | null }
export type Gap = { id: number; conversation_id: string; question: string; answered: 'no' | 'partly'; created_at: string }
export type Summary = { open: boolean; step: 'hour' | 'day'; totals: Totals; before: Totals | null; types: { type: string | null; count: number }[]; ratings: { source: Source; rating: Rating; count: number }[]; timeline: Slot[]; stages: Stage[]; gaps: Gap[]; chats: ChatRow[] }
export type DetailMessage = { id: number; role: 'user' | 'assistant'; text: string; type: string | null; answered: string | null; created_at: string; jobs: number; file: boolean; human: Rating | null; ai: Rating | null }
export type Detail = { title: string; created_at: string; summary: string; messages: DetailMessage[]; calls: (Stage & { question_id: number | null; ms: number })[] }

export const PERIODS = [{ days: 1, name: 'Today' }, { days: 7, name: 'Last 7 days' }, { days: 30, name: 'Last 30 days' }, { days: 0, name: 'All time' }] as const
export const TYPES: Record<string, string> = { programs: 'Programs & courses', admission: 'Fees, dates & admission', jobs: 'Job opportunities', career: 'Career guidance', about: 'About Alumnx', other: 'Greetings & other' }
export const STAGES: Record<string, string> = { agent: 'Deciding and answering', kb_search: 'Knowledge Base search', resume: 'Reading resumes', summary: 'Summarising long chats', label: 'Question type and sentiment' }
export const SOURCES: Record<Source, string> = { human: 'Human Provided', ai: 'AI Evaluated' }

export const whole = (n: number) => Math.round(n).toLocaleString('en-IN')
/** Fixed decimals, without zeros that say nothing: 80.0 becomes 80. */
const short = (n: number, decimals: number) => String(Number(n.toFixed(decimals)))
export const compact = (n: number) => (n < 10_000 ? whole(n) : n < 1e6 ? `${short(n / 1e3, n < 1e5 ? 1 : 0)}K` : `${short(n / 1e6, 2)}M`)
export const dollars = (n: number) => (n === 0 ? '$0' : n < 0.0001 ? '<$0.0001' : n < 0.01 ? `$${n.toFixed(4)}` : n < 1 ? `$${n.toFixed(3)}` : `$${n.toFixed(2)}`)
export const percent = (n: number) => `${Math.round(n * 100)}%`
export const time = (d: Date) => d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }).toUpperCase()
export const when = (iso: string) => `${new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}, ${time(new Date(iso))}`

export const signIn = (password: string) => call<null>('/api/admin/login', { method: 'POST', body: JSON.stringify({ password }) })
export const signOut = () => call<null>('/api/admin/logout', { method: 'POST' })
export const getSummary = (days: number) => call<Summary>(`/api/admin/summary?days=${days}`)
export const getDetail = (id: string) => call<Detail>(`/api/admin/chats/${id}`)
export const labelMissing = () => call<{ labelled: number }>('/api/admin/label-missing', { method: 'POST' })
