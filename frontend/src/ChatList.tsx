import { useState } from 'react'
import { NewChatIcon } from './icons'
import { listTime } from './time'
import type { Chat } from './useChats'

function SavedResume({ name, onForget }: { name: string; onForget: () => Promise<void> }) {
  const [state, setState] = useState<'idle' | 'busy' | 'failed'>('idle')
  const forget = () => {
    setState('busy')
    onForget().catch(() => setState('failed'))
  }
  return (
    <p className="note resume">
      <span title={name}>{state === 'failed' ? "It wasn't removed." : `Resume: ${name}`}</span>
      <button type="button" disabled={state === 'busy'} onClick={forget}>{state === 'failed' ? 'Try again' : 'Remove'}</button>
    </p>
  )
}

type Props = { alone: boolean; resume: string | null; onForgetResume: () => Promise<void>; chats: Chat[] | null; failed: boolean; openId: string | null; waiting: ReadonlySet<string>; onOpen: (id: string) => void; onNew: () => void; onRetry: () => void }

export function ChatList({ alone, resume, onForgetResume, chats, failed, openId, waiting, onOpen, onNew, onRetry }: Props) {
  // On a phone the list is the whole page, so it takes the page's main heading.
  const [Box, Heading] = alone ? (['main', 'h1'] as const) : (['aside', 'h2'] as const)
  return (
    <Box className="list" aria-label="Your chats">
      <header className="bar">
        <Heading>Chats</Heading>
        <button className="icon" type="button" onClick={onNew} title="New chat" aria-label="Start a new chat"><NewChatIcon /></button>
      </header>
      {failed && <p className="note" role="alert">Your chats didn't load. <button type="button" onClick={onRetry}>Try again</button></p>}
      {!failed && !chats && <p className="note" role="status">Loading your chats…</p>}
      {chats && !chats.length && <p className="note">Your chats will appear here.</p>}
      <ul>
        {chats?.map((chat) => (
          <li key={chat.id}>
            <button type="button" aria-current={chat.id === openId || undefined} onClick={() => onOpen(chat.id)}>
              <span className="title">{chat.title}</span>
              <time dateTime={chat.time.toISOString()}>{listTime(chat.time)}</time>
              <span className="preview">{waiting.has(chat.id) ? <em>typing…</em> : chat.preview.replace(/[*\n]+/g, ' ')}</span>
            </button>
          </li>
        ))}
      </ul>
      {resume && <SavedResume name={resume} onForget={onForgetResume} />}
      <p className="note foot">This is a demo. Your questions and the replies appear on a public dashboard, so please don't share personal details.</p>
    </Box>
  )
}
