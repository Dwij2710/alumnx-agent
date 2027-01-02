import { Fragment, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { AttachIcon, BackIcon, BookIcon, DeleteIcon, SendIcon, Ticks } from './icons'
import { FileCard, JobCards } from './Cards'
import { RatingButtons } from './Rating'
import { RichText } from './RichText'
import { clock, dayName } from './time'
import type { Rating } from './api'
import type { Message, Thread } from './useChats'

const SUGGESTIONS = ['What programs do you offer?', 'What is the fee?', 'When does the next cohort start?', 'How do I become an FDE?']

/** Several parts of one section are shown once, as the section itself. */
function sourceNames(sources: string[]) {
  const main = (s: string) => s.split(': ')[0]
  return [...new Set(sources.map((s) => (sources.filter((other) => main(other) === main(s)).length > 1 ? main(s) : s)))]
}

type Props = { thread: Thread; waiting: boolean; saved: boolean; onBack?: () => void; onSend: (text: string, retryKey?: string, file?: File) => void; onUpload: (file: File, retryKey?: string) => void; onRate: (messageId: number, rating: Rating) => Promise<void>; onDelete: () => Promise<void>; onReload: () => void }

function Bubble({ message: m, waiting, onRetry, onPickFile, onRate }: { message: Message; waiting: boolean; onRetry: () => void; onPickFile: () => void; onRate: Props['onRate'] }) {
  const sources = sourceNames(m.sources ?? [])
  return (
    <div className={`bubble ${m.from === 'me' ? 'mine' : 'theirs'}`}>
      {m.attachment && <FileCard file={m.attachment} />}
      {m.from === 'me' ? <p className="plain">{m.text}</p> : <RichText text={m.text} />}
      {!!m.jobs?.length && <JobCards jobs={m.jobs} />}
      {!!sources.length && <p className="sources"><BookIcon /><span>{sources.length > 1 ? 'Sources' : 'Source'}: {sources.join(' · ')}</span></p>}
      {m.from === 'assistant' && m.id !== undefined && <RatingButtons rating={m.rating ?? null} onRate={(rating) => onRate(m.id!, rating)} />}
      {m.state !== 'failed' && <span className="meta"><time dateTime={m.time.toISOString()}>{clock(m.time)}</time>{m.from === 'me' && <Ticks read={m.state === 'read'} />}</span>}
      {m.state === 'failed' && <p className="failed" role="alert">{m.problem} <button type="button" disabled={waiting} onClick={m.canRetry ? onRetry : onPickFile}>{m.canRetry ? 'Try again' : 'Choose another file'}</button></p>}
    </div>
  )
}

export function ChatView({ thread, waiting, saved, onBack, onSend, onUpload, onRate, onDelete, onReload }: Props) {
  const [draft, setDraft] = useState('')
  const [deleting, setDeleting] = useState<'no' | 'yes' | 'failed'>('no')
  const list = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const picker = useRef<HTMLInputElement>(null)
  const replacing = useRef<string | undefined>(undefined)
  const shown = useRef(0)
  const { messages, status } = thread

  // An old chat opens at its newest message. After that, new messages scroll in smoothly.
  useLayoutEffect(() => {
    const box = list.current
    if (!box || !messages.length) return
    const smooth = shown.current > 0 && !matchMedia('(prefers-reduced-motion: reduce)').matches
    box.scrollTo({ top: box.scrollHeight, behavior: smooth ? 'smooth' : 'instant' })
    shown.current = messages.length
  }, [messages, waiting])

  useEffect(() => {
    const box = input.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, 130)}px`
  }, [draft])

  function submit(event: FormEvent | KeyboardEvent) {
    event.preventDefault()
    if (waiting || status !== 'ready' || !draft.trim()) return
    onSend(draft)
    setDraft('')
    input.current?.focus()
  }

  /** Opens the file chooser. With a key, the new file takes the place of one that could not be read. */
  function pickFile(replaceKey?: string) {
    replacing.current = replaceKey
    picker.current?.click()
  }

  async function confirmDelete() {
    setDeleting('yes')
    try {
      await onDelete()
    } catch {
      setDeleting('failed')
    }
  }

  return (
    <main className="chat">
      <header className="bar">
        {onBack && <button className="icon back" type="button" onClick={onBack} aria-label="Back to your chats"><BackIcon /></button>}
        <img className="avatar" src="/favicon.svg" alt="" width="42" height="42" />
        <div className="who">
          <h1>Alumnx AI Labs Assistant</h1>
          <p>{waiting ? 'typing…' : 'online'}</p>
        </div>
        {saved && <button className="icon" type="button" disabled={waiting} onClick={() => { setDeleting('no'); dialog.current?.showModal() }} title="Delete chat" aria-label="Delete this chat"><DeleteIcon /></button>}
      </header>

      <div className="thread" role="log" aria-label="Messages" tabIndex={0} ref={list}>
        {status === 'ready' && (
          <>
            {!messages.length && (
              <>
                <p className="day">Today</p>
                <div className="bubble theirs"><p>Hi! I'm the Alumnx AI Labs assistant. Ask me about our programs, fees, dates or a career in AI. You can also attach your resume and I'll find jobs that fit you.</p><p className="small">This is a demo. Questions and replies appear on a public dashboard, so please don't share personal details.</p></div>
                <div className="suggestions">{SUGGESTIONS.map((question) => <button key={question} type="button" onClick={() => onSend(question)}>{question}</button>)}<button type="button" className="main" onClick={() => pickFile()}><AttachIcon />Find jobs for my resume</button></div>
              </>
            )}
            {messages.map((m, i) => (
              <Fragment key={m.key}>
                {(i === 0 || dayName(messages[i - 1].time) !== dayName(m.time)) && <p className="day">{dayName(m.time)}</p>}
                <Bubble message={m} waiting={waiting} onRetry={() => onSend(m.text, m.key, m.file)} onPickFile={() => pickFile(m.key)} onRate={onRate} />
              </Fragment>
            ))}
            {waiting && <div className="bubble theirs typing" role="status" aria-label="The assistant is typing"><i /><i /><i /></div>}
          </>
        )}
        {status === 'loading' && <p className="day" role="status">Opening your chat…</p>}
        {status === 'failed' && <p className="day" role="alert">This chat didn't load. <button type="button" onClick={onReload}>Try again</button></p>}
      </div>

      <form className="composer" onSubmit={submit}>
        <input
          ref={picker} type="file" hidden accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" aria-label="Resume file"
          onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) onUpload(file, replacing.current) }}
        />
        <button className="attach" type="button" disabled={waiting || status !== 'ready'} onClick={() => pickFile()} title="Attach your resume (PDF or Word)" aria-label="Attach your resume, PDF or Word"><AttachIcon /></button>
        <textarea ref={input} rows={1} value={draft} maxLength={2000} placeholder="Type a message" aria-label="Type a message" onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e) }} />
        <button className="send" type="submit" disabled={waiting || status !== 'ready' || !draft.trim()} aria-label="Send"><SendIcon /></button>
      </form>

      <dialog ref={dialog} aria-labelledby="delete-title">
        <h2 id="delete-title">Delete this chat?</h2>
        <p>Its messages will be removed for good.</p>
        {deleting === 'failed' && <p className="problem" role="alert">It wasn't deleted. Please try again.</p>}
        <div>
          <button type="button" onClick={() => dialog.current?.close()}>Keep chat</button>
          <button type="button" className="danger" disabled={deleting === 'yes'} onClick={() => void confirmDelete()}>{deleting === 'yes' ? 'Deleting…' : 'Delete chat'}</button>
        </div>
      </dialog>
    </main>
  )
}
