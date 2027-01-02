import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, type Rating } from '../api'
import { Face, RATINGS } from '../Rating'
import { Bars, Columns, FeelingLegend, SplitBar } from './charts'
import { compact, dollars, getDetail, getSummary, labelMissing, percent, PERIODS, signIn, signOut, SOURCES, STAGES, time, TYPES, when, whole, type Detail, type Source, type Stage, type Summary } from './data'
import './dashboard.css'

const VIOLET = '#6a4ce2'
const ORANGE = '#f47230'
const ADDRESS = /^#\/chat\/([0-9a-f-]{36})$/
const openChat = () => location.hash.match(ADDRESS)?.[1] ?? null

const Feeling = ({ rating, source }: { rating: Rating | null; source: Source | null }) =>
  rating && source ? (
    <span className={`feeling ${rating}`}><Face rating={rating} size={17} />{RATINGS.find((r) => r.value === rating)!.name}<small className={source}>{SOURCES[source]}</small></span>
  ) : <span className="none">Not rated</span>

function Card({ title, note, children, wide }: { title: string; note?: string; children: ReactNode; wide?: boolean }) {
  return <section className={wide ? 'card wide' : 'card'}><h2>{title}</h2>{note && <p className="sub">{note}</p>}{children}</section>
}

function StageTable({ rows }: { rows: Stage[] }) {
  return (
    <div className="scroll">
      <table>
        <thead><tr><th>Stage</th><th>Model</th><th className="num">Calls</th><th className="num">Input</th><th className="num">Cached</th><th className="num">Output</th><th className="num">Thinking</th><th className="num">Cost</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.stage + r.model}><td>{STAGES[r.stage] ?? r.stage}</td><td className="soft">{r.model}</td><td className="num">{whole(r.calls)}</td><td className="num">{whole(r.input)}</td><td className="num">{whole(r.cached)}</td><td className="num">{whole(r.output)}</td><td className="num">{whole(r.thinking)}</td><td className="num">{dollars(r.cost)}</td></tr>)}</tbody>
      </table>
    </div>
  )
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setProblem('')
    try {
      await signIn(password)
      onDone()
    } catch (error) {
      setProblem((error as Error).message)
      setBusy(false)
    }
  }
  return (
    <main className="signin">
      <form onSubmit={submit}>
        <img src="/favicon.svg" alt="" width="52" height="52" />
        <h1>Analytics dashboard</h1>
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" autoFocus required value={password} onChange={(e) => setPassword(e.target.value)} aria-describedby="problem" />
        <p id="problem" role="alert">{problem}</p>
        <button disabled={busy || !password}>{busy ? 'Signing in…' : 'Sign in'}</button>
        <a href="/">Open the chat</a>
      </form>
    </main>
  )
}

function Overview({ data, days }: { data: Summary; days: number }) {
  const { totals, before } = data
  const change = (key: 'conversations' | 'questions' | 'tokens' | 'cost', format: (n: number) => string) => {
    if (!before?.questions) return null
    const difference = totals[key] - before[key]
    return difference === 0 ? 'Same as the period before' : `${difference > 0 ? '+' : '−'}${format(Math.abs(difference))} vs the period before`
  }
  const count = (source: Source, rating: Rating) => data.ratings.find((r) => r.source === source && r.rating === rating)?.count ?? 0
  const counts = (source: Source) => ({ happy: count(source, 'happy'), neutral: count(source, 'neutral'), not_happy: count(source, 'not_happy') })
  const [human, ai] = [counts('human'), counts('ai')]
  const sum = (c: Record<Rating, number>) => c.happy + c.neutral + c.not_happy
  const rated = sum(human) + sum(ai)
  const share = (n: number) => `${whole(n)} ${n === 1 ? 'reply' : 'replies'}${rated ? `, ${percent(n / rated)}` : ''}`
  const slots = data.timeline.map((t) => new Date(t.slot))
  const short = slots.map((d) => (data.step === 'hour' ? d.toLocaleTimeString('en-IN', { hour: 'numeric' }).toUpperCase() : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })))
  const long = slots.map((d) => (data.step === 'hour' ? `${time(d)} to ${time(new Date(d.getTime() + 3_600_000))}` : d.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })))
  const per = data.step === 'hour' ? 'hour' : 'day'

  if (!totals.questions) return <p className="nothing">No conversations in this period{days ? '. Try a longer one.' : ' yet.'}</p>
  return (
    <>
      <section className="tiles" aria-label="Totals">
        <div><h2>Conversations</h2><b>{whole(totals.conversations)}</b><small>{change('conversations', whole)}</small></div>
        <div><h2>Questions</h2><b>{whole(totals.questions)}</b><small>{change('questions', whole)}</small></div>
        <div><h2>Happy replies</h2><b>{totals.happy === null ? '–' : percent(totals.happy)}</b><small>{whole(rated)} rated by users or AI</small></div>
        <div><h2>Tokens</h2><b>{compact(totals.tokens)}</b><small>{change('tokens', compact)}</small></div>
        <div><h2>Estimated cost</h2><b>{dollars(totals.cost)}</b><small>{dollars(totals.cost / totals.questions)} a question</small></div>
      </section>
      <Card title="Question types" note="Questions asked, by topic">
        <Bars rows={data.types.map((t) => ({ name: t.type ? (TYPES[t.type] ?? t.type) : 'Not sorted yet', count: t.count }))} />
      </Card>
      <Card title="User satisfaction" note="Each reply counts once. A user's own rating replaces the AI's.">
        <FeelingLegend />
        <SplitBar name="Human Provided" note={share(sum(human))} counts={human} />
        <SplitBar name="AI Evaluated" note={share(sum(ai))} counts={ai} />
      </Card>
      <Card title={`Tokens per ${per}`}>
        <Columns title={`Tokens per ${per}`} labels={short} longLabels={long} format={compact} series={[{ name: 'Input', color: VIOLET, values: data.timeline.map((t) => t.input) }, { name: 'Output and thinking', color: ORANGE, values: data.timeline.map((t) => t.output) }]} />
      </Card>
      <Card title={`Estimated cost per ${per}`} note="US dollars">
        <Columns title={`Estimated cost per ${per}`} labels={short} longLabels={long} format={dollars} axis={(n) => `$${Number(n.toPrecision(2))}`} series={[{ name: 'Cost', color: VIOLET, values: data.timeline.map((t) => t.cost) }]} />
      </Card>
      <Card title="Questions the Knowledge Base didn't fully answer" note="Adding these answers to the Knowledge Base would help the most." wide>
        {data.gaps.length ? (
          <ul className="gaps">{data.gaps.map((g) => <li key={g.id}><a href={`#/chat/${g.conversation_id}`}>{g.question}</a><span className={g.answered}>{g.answered === 'no' ? 'Not answered' : 'Partly answered'}</span><time>{when(g.created_at)}</time></li>)}</ul>
        ) : <p className="none">None in this period.</p>}
      </Card>
      <Card title="Cost by stage" note="Tokens and cost for each step the agent takes" wide><StageTable rows={data.stages} /></Card>
      <Card title="Conversations" note={`The latest ${whole(data.chats.length)}. Open one to see its messages and the cost of each question.`} wide>
        <div className="scroll">
          <table>
            <thead><tr><th>First question</th><th>Satisfaction</th><th className="num">Questions</th><th className="num">Tokens in / out</th><th className="num">Cost</th><th className="num">Last message</th></tr></thead>
            <tbody>{data.chats.map((c) => <tr key={c.id}><td className="first"><a href={`#/chat/${c.id}`}>{c.title}</a></td><td><Feeling rating={c.rating} source={c.source} /></td><td className="num">{whole(c.questions)}</td><td className="num">{whole(c.input)} / {whole(c.output)}</td><td className="num">{dollars(c.cost)}</td><td className="num">{when(c.updated_at)}</td></tr>)}</tbody>
          </table>
        </div>
      </Card>
    </>
  )
}

function Conversation({ id, onSignedOut }: { id: string; onSignedOut: () => void }) {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let current = true
    getDetail(id).then((d) => current && setDetail(d), (error: ApiError) => current && (error.status === 401 ? onSignedOut() : setProblem(error.message)))
    return () => { current = false }
  }, [id, onSignedOut])
  if (problem) return <p className="nothing" role="alert">{problem} <a href="#/">Back to the dashboard</a></p>
  if (!detail) return <p className="nothing" role="status">Opening the conversation…</p>

  const add = (rows: Stage[]) => rows.reduce((t, r) => ({ input: t.input + r.input, output: t.output + r.output + r.thinking, cost: t.cost + r.cost }), { input: 0, output: 0, cost: 0 })
  const total = add(detail.calls)
  const questions = detail.messages.filter((m) => m.role === 'user').length
  return (
    <>
      <nav><a href="#/">← All conversations</a></nav>
      <h2 className="heading">{detail.title}</h2>
      <section className="tiles four" aria-label="Conversation totals">
        <div><h2>Questions</h2><b>{whole(questions)}</b><small>Started {when(detail.created_at)}</small></div>
        <div><h2>Input tokens</h2><b>{whole(total.input)}</b></div>
        <div><h2>Output tokens</h2><b>{whole(total.output)}</b><small>Including thinking</small></div>
        <div><h2>Estimated cost</h2><b>{dollars(total.cost)}</b><small>{dollars(total.cost / Math.max(questions, 1))} a question</small></div>
      </section>
      <Card title="Messages" wide>
        <ol className="messages">
          {detail.messages.map((m) => {
            const calls = detail.calls.filter((c) => c.question_id === m.id)
            const cost = add(calls)
            return (
              <li key={m.id} className={m.role}>
                <header><b>{m.role === 'user' ? 'User' : 'Assistant'}</b><time>{when(m.created_at)}</time>
                  {m.type && <span className="tag">{TYPES[m.type] ?? m.type}</span>}
                  {(m.answered === 'no' || m.answered === 'partly') && <span className={`tag ${m.answered}`}>{m.answered === 'no' ? 'Not answered' : 'Partly answered'}</span>}
                </header>
                {m.file && <p className="soft">Attached a resume</p>}
                <p className="text">{m.text}</p>
                {m.jobs > 0 && <p className="soft">Showed {m.jobs} job {m.jobs === 1 ? 'card' : 'cards'}</p>}
                {(m.human || m.ai) && <p className="ratings">{m.human && <Feeling rating={m.human} source="human" />}{m.ai && <Feeling rating={m.ai} source="ai" />}</p>}
                {calls.length > 0 && <details><summary>{dollars(cost.cost)} for this question, {whole(cost.input)} tokens in and {whole(cost.output)} out</summary><StageTable rows={calls} /></details>}
              </li>
            )
          })}
        </ol>
      </Card>
      {detail.summary && <Card title="What the agent remembers from earlier messages" wide><p className="text">{detail.summary}</p></Card>}
    </>
  )
}

export default function Dashboard() {
  const [days, setDays] = useState<number>(7)
  const [data, setData] = useState<Summary | null>(null)
  const [signedOut, setSignedOut] = useState(false)
  const [problem, setProblem] = useState('')
  const [loading, setLoading] = useState(true)
  const [updated, setUpdated] = useState<Date | null>(null)
  const [chat, setChat] = useState(openChat)
  const leave = useCallback(() => setSignedOut(true), [])

  useEffect(() => {
    document.title = 'Analytics dashboard | Alumnx AI Labs Assistant'
    const update = () => { setChat(openChat()); scrollTo(0, 0) }
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])

  const load = useCallback(async (period: number) => {
    setLoading(true)
    try {
      setData(await getSummary(period))
      setUpdated(new Date())
      setProblem('')
      // Sort any questions that were missed while the model was busy, then show the new numbers.
      const { labelled } = await labelMissing().catch(() => ({ labelled: 0 }))
      if (labelled) setData(await getSummary(period))
    } catch (error) {
      if ((error as ApiError).status === 401) setSignedOut(true)
      else setProblem((error as Error).message)
    } finally {
      setLoading(false)
    }
  }, [])
  // oxlint-disable-next-line react/set-state-in-effect -- loads from the server when the period changes
  useEffect(() => { if (!signedOut) void load(days) }, [days, signedOut, load])

  if (signedOut) return <SignIn onDone={() => setSignedOut(false)} />
  if (!data && !problem) return <p className="nothing" role="status">Loading the dashboard…</p>
  return (
    <div className="dashboard">
      <header className="top">
        <img src="/favicon.svg" alt="" width="40" height="40" />
        <div><h1>Analytics dashboard</h1><p>Alumnx AI Labs Assistant</p></div>
        <a href="/">Open the chat</a>
        {data && !data.open && <button type="button" onClick={() => void signOut().finally(() => { setData(null); setSignedOut(true) })}>Sign out</button>}
      </header>
      <main>
        {chat ? <Conversation key={chat} id={chat} onSignedOut={leave} /> : (
          <>
            <div className="filters">
              <div role="group" aria-label="Period">{PERIODS.map((p) => <button key={p.days} type="button" aria-pressed={days === p.days} onClick={() => setDays(p.days)}>{p.name}</button>)}</div>
              <p>{updated && `Updated ${time(updated)}`}<button type="button" disabled={loading} onClick={() => void load(days)}>{loading ? 'Updating…' : 'Refresh'}</button></p>
            </div>
            {problem && <p className="problem" role="alert">{problem}</p>}
            {data && <div className="grid-page" aria-busy={loading}><Overview data={data} days={days} /></div>}
          </>
        )}
      </main>
    </div>
  )
}
