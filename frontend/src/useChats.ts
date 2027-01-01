import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, deleteChat, deleteResume, getChat, getChats, getResume, rateReply, sendMessage, sendResume, type Attachment, type Job, type Rating } from './api'

export type Message = { key: string; id?: number; rating?: Rating | null; from: 'me' | 'assistant'; text: string; time: Date; sources?: string[]; jobs?: Job[]; attachment?: Attachment | null; file?: File; state?: 'sending' | 'read' | 'failed'; problem?: string; canRetry?: boolean }
export type Chat = { id: string; title: string; time: Date; preview: string }
export type Thread = { status: 'loading' | 'ready' | 'failed'; messages: Message[] }

export const RESUME_QUESTION = 'Here is my resume. Which jobs fit me?'
const MAX_BYTES = 4 * 1024 * 1024
const UUID = /^#\/chat\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$/
const readAddress = () => location.hash.match(UUID)?.[1] ?? null
const byNewest = (a: Chat, b: Chat) => b.time.getTime() - a.time.getTime()

/** The open chat lives in the address (#/chat/id), so refresh, back and bookmarks all work. */
export function useChats(isPhone: boolean) {
  const [openId, setOpenId] = useState(readAddress)
  const [chats, setChats] = useState<Chat[] | null>(null)
  const [listFailed, setListFailed] = useState(false)
  const [threads, setThreads] = useState<Record<string, Thread>>({})
  const [waiting, setWaiting] = useState<ReadonlySet<string>>(new Set())
  const [resume, setResume] = useState<string | null>(null)
  const requested = useRef(new Set<string>())

  useEffect(() => {
    const update = () => setOpenId(readAddress())
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])

  const open = useCallback((id: string | null, replace = false) => {
    const address = id ? `#/chat/${id}` : '#/'
    if (replace) {
      history.replaceState(null, '', address)
      setOpenId(id)
    } else location.hash = address
  }, [])

  const newChat = useCallback((replace = false) => {
    const id = crypto.randomUUID()
    requested.current.add(id)
    setThreads((old) => ({ ...old, [id]: { status: 'ready', messages: [] } }))
    open(id, replace)
  }, [open])

  const loadList = useCallback(async () => {
    try {
      const saved = await getChats()
      setListFailed(false)
      setChats(saved.map((c) => ({ id: c.id, title: c.title, time: new Date(c.updated_at), preview: c.preview ?? '' })))
    } catch {
      setListFailed(true)
    }
  }, [])
  // oxlint-disable-next-line react/set-state-in-effect -- state is set only after the server answers
  useEffect(() => void loadList(), [loadList])

  useEffect(() => {
    getResume().then((saved) => setResume(saved.name), () => {}) // only a label, so a failure can be ignored
  }, [])

  // With no chat in the address: a laptop opens the newest chat, a phone shows the list, and a first visit starts a chat.
  useEffect(() => {
    if (openId || !chats) return
    // oxlint-disable-next-line react/set-state-in-effect -- keeps the address bar, an outside system, in step
    if (!chats.length) newChat(true)
    else if (!isPhone) open(chats[0].id, true)
  }, [openId, chats, isPhone, newChat, open])

  const loadThread = useCallback(async (id: string) => {
    requested.current.add(id)
    let thread: Thread
    try {
      const saved = await getChat(id)
      thread = { status: 'ready', messages: saved.map((m) => ({ key: `saved-${m.id}`, id: m.id, rating: m.rating, from: m.role === 'user' ? 'me' : 'assistant', text: m.text, sources: m.sources, jobs: m.jobs, attachment: m.attachment, time: new Date(m.created_at), state: 'read' })) }
    } catch (error) {
      // An address with no saved chat behind it is simply a new chat.
      thread = { status: (error as ApiError).status === 404 ? 'ready' : 'failed', messages: [] }
    }
    setThreads((old) => ({ ...old, [id]: thread }))
  }, [])
  useEffect(() => {
    if (openId && !requested.current.has(openId)) void loadThread(openId)
  }, [openId, loadThread])

  const edit = (id: string, change: (messages: Message[]) => Message[]) =>
    setThreads((old) => (old[id] ? { ...old, [id]: { ...old[id], messages: change(old[id].messages) } } : old))

  async function send(id: string, text: string, retryKey?: string, file?: File) {
    const message = text.trim()
    if (!message || waiting.has(id)) return
    const key = retryKey ?? crypto.randomUUID()
    setWaiting((old) => new Set(old).add(id))
    edit(id, (old) => [...old.filter((m) => m.key !== key), { key, from: 'me', text: message, file, attachment: file && { name: file.name, size: file.size }, time: new Date(), state: 'sending' }])
    try {
      if (file && file.size > MAX_BYTES) throw new ApiError('This file is larger than 4 MB. Please upload a smaller one.', 413)
      const reply = file ? await sendResume(file, id) : await sendMessage(message, id)
      if (file) setResume(file.name)
      const time = new Date(reply.created_at)
      edit(id, (old) => [...old.map((m) => (m.key === key ? { ...m, state: 'read' as const } : m)), { key: `saved-${reply.id}`, id: reply.id, from: 'assistant', text: reply.text, sources: reply.sources, jobs: reply.jobs, time }])
      setChats((old) => {
        const title = old?.find((c) => c.id === id)?.title ?? (message.length <= 60 ? message : `${message.slice(0, 57).trimEnd()}...`)
        return [{ id, title, time, preview: reply.text }, ...(old ?? []).filter((c) => c.id !== id)].sort(byNewest)
      })
    } catch (error) {
      edit(id, (old) => old.map((m) => (m.key === key ? { ...m, state: 'failed', problem: (error as Error).message, canRetry: ![413, 415].includes((error as ApiError).status) } : m)))
    } finally {
      setWaiting((old) => new Set([...old].filter((other) => other !== id)))
    }
  }

  function reloadThread(id: string) {
    setThreads((old) => ({ ...old, [id]: { status: 'loading', messages: [] } }))
    void loadThread(id)
  }

  async function rate(chatId: string, messageId: number, rating: Rating) {
    const before = threads[chatId]?.messages.find((m) => m.id === messageId)?.rating
    const show = (value?: Rating | null) => edit(chatId, (old) => old.map((m) => (m.id === messageId ? { ...m, rating: value } : m)))
    show(rating)
    try {
      await rateReply(messageId, rating)
    } catch (error) {
      show(before)
      throw error
    }
  }

  async function forgetResume() {
    await deleteResume()
    setResume(null)
  }

  async function remove(id: string) {
    await deleteChat(id)
    setChats((old) => (old ?? []).filter((c) => c.id !== id))
    setThreads(({ [id]: _gone, ...rest }) => rest)
    open(null, true)
  }

  return { resume, forgetResume, rate, openId, chats, listFailed, threads, waiting, open, newChat, loadList, reloadThread, send, remove }
}
