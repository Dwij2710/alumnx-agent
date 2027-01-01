import { useSyncExternalStore } from 'react'
import { ChatList } from './ChatList'
import { ChatView } from './ChatView'
import { RESUME_QUESTION, useChats } from './useChats'

const phone = matchMedia('(max-width: 759px)')
const watchPhone = (changed: () => void) => {
  phone.addEventListener('change', changed)
  return () => phone.removeEventListener('change', changed)
}

export default function App() {
  const isPhone = useSyncExternalStore(watchPhone, () => phone.matches)
  const { resume, forgetResume, rate, openId, chats, listFailed, threads, waiting, open, newChat, loadList, reloadThread, send, remove } = useChats(isPhone)
  const thread = openId ? (threads[openId] ?? { status: 'loading' as const, messages: [] }) : null

  return (
    <div className="shell">
      {(!isPhone || !openId) && (
        <ChatList alone={isPhone} resume={resume} onForgetResume={forgetResume} chats={chats} failed={listFailed} openId={openId} waiting={waiting} onOpen={open} onNew={() => newChat()} onRetry={() => void loadList()} />
      )}
      {openId && thread ? (
        <ChatView
          key={openId}
          thread={thread}
          waiting={waiting.has(openId)}
          saved={!!chats?.some((c) => c.id === openId)}
          onBack={isPhone ? () => open(null) : undefined}
          onSend={(text, retryKey, file) => void send(openId, text, retryKey, file)}
          onUpload={(file, retryKey) => void send(openId, RESUME_QUESTION, retryKey, file)}
          onRate={(messageId, rating) => rate(openId, messageId, rating)}
          onDelete={() => remove(openId)}
          onReload={() => reloadThread(openId)}
        />
      ) : (
        !isPhone && <main className="chat empty" />
      )}
    </div>
  )
}
