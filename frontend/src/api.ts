export type Job = { title: string; company: string; url: string; mode: string; experience: string; location: string; match?: string; reason?: string; missing?: string[] }
export type Attachment = { name: string; size: number }
export type Reply = { id: number; text: string; sources: string[]; jobs: Job[]; created_at: string }
export type Rating = 'happy' | 'neutral' | 'not_happy'
export type SavedMessage = Reply & { role: 'user' | 'assistant'; attachment: Attachment | null; rating: Rating | null }
export type SavedChat = { id: string; title: string; updated_at: string; preview: string | null }

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { ...init, headers: typeof init.body === 'string' ? { 'Content-Type': 'application/json' } : undefined, signal: AbortSignal.timeout(65_000) })
  } catch {
    throw new ApiError("I couldn't reach the server. Check your connection and try again.", 0)
  }
  const data = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : 'Something went wrong. Please try again.', response.status)
  return data as T
}

export const getChats = () => call<SavedChat[]>('/api/chats')
export const getChat = (id: string) => call<SavedMessage[]>(`/api/chats/${id}`)
export const deleteChat = (id: string) => call<null>(`/api/chats/${id}`, { method: 'DELETE' })
export const rateReply = (id: number, rating: Rating) => call<null>(`/api/messages/${id}/rating`, { method: 'PUT', body: JSON.stringify({ rating }) })
export const getResume = () => call<{ name: string | null }>('/api/resume')
export const deleteResume = () => call<null>('/api/resume', { method: 'DELETE' })
export function sendResume(file: File, chatId: string) {
  const body = new FormData()
  body.append('chat_id', chatId)
  body.append('file', file)
  return call<Reply>('/api/resume', { method: 'POST', body })
}
export const sendMessage = (message: string, chatId: string) =>
  call<Reply>('/api/chat', { method: 'POST', body: JSON.stringify({ message, chat_id: chatId }) })
