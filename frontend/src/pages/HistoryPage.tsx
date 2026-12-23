import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { apiGet } from '../lib/api'
import { useTracker } from '../features/tracker/data'
import './HistoryPage.css'

type Mail = {
  id: string
  assigned: string | null
  selected: string | null
  manual: boolean
  seed: boolean
  subject: string
  body: string
  label?: string
  event: string
  at: string
  thread: string
  reason: string
  candidates: string[]
}
type Board = {
  running: boolean
  failure: string | null
  digest: string
  version: number
  model: string
  cards: Record<string, { company: string; role: string }>
  messages: Mail[]
  embedding_seconds: number
  scores: Record<
    string,
    {
      correct: number
      wrong: number
      review: number
      queries: number
      retrieved: number
      seconds: number
      calls: number
    }
  >
}
export default function HistoryPage({ live = false }: { live?: boolean }) {
  const endpoint = live ? '/mailbox/test/history/' : '/evaluation/history/'
  const { owner, csrf } = useTracker()
  const client = useQueryClient()
  const key = ['history-replay', owner, endpoint]
  const { data, error, refetch } = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Board>(endpoint, signal),
    retry: false,
    refetchInterval: (q) => (q.state.data?.running ? 2500 : false),
  })
  const [filter, setFilter] = useState('')
  const [focus, setFocus] = useState(window.location.hash === '#review' ? 'review' : '')
  const [stage, setStage] = useState('')
  const [status, setStatus] = useState('')
  const replay = useMutation({
    mutationFn: async () => {
      const response = await fetch('/api/v1' + endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ action: 'replay' }),
      })
      if (!response.ok) throw new Error('Replay unavailable')
    },
    onSuccess: async () => {
      setStatus('')
      await refetch()
    },
  })
  const save = useMutation({
    mutationFn: async ({ message, target }: { message: string; target: string | null }) => {
      const response = await fetch('/api/v1' + endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ message, target, version: data?.version, digest: data?.digest }),
      })
      if (!response.ok) throw new Error('Save failed')
      return (await response.json()) as Board
    },
    onSuccess: (next, vars) => {
      client.setQueryData(key, next)
      setStatus(vars.target ? 'Saved to ' + next.cards[vars.target].company : 'Moved to review')
    },
  })
  if (error)
    return (
      <section>
        <h1>Application histories</h1>
        <p>
          {live
            ? 'No live run is available for this account.'
            : 'Could not load the synthetic comparison.'}
        </p>
        <button onClick={() => void refetch()}>Retry</button>
      </section>
    )
  if (!data) return <p role="status">Loading histories…</p>
  const { cards, messages, scores, model } = data
  const pending = messages.filter((m) => !m.assigned)
  const ids = Object.keys(cards).sort((a, b) => cards[a].company.localeCompare(cards[b].company))
  const title = (id: string) => cards[id].company + ' · ' + cards[id].role
  const grouped = ids.map((id) => ({ id, rows: messages.filter((m) => m.assigned === id) }))
  const list = grouped.filter(
    ({ id, rows }) =>
      title(id).toLowerCase().includes(filter.trim().toLowerCase()) &&
      (!stage || rows.at(-1)?.event === stage),
  )
  const current = list.find((item) => item.id === focus) ?? list[0]
  const review = focus === 'review'
  const rows = review ? pending : (current?.rows ?? [])
  const score = scores[model]
  return (
    <section className="history-lab">
      {live ? (
        import.meta.env.VITE_MAIL_TEST === '1' ? (
          <Link to="/mailbox-test">← Gmail test results</Link>
        ) : (
          <Link to="/applications">← Applications</Link>
        )
      ) : (
        <Link to="/evaluation">← AI evaluation</Link>
      )}
      <h1>Application histories</h1>
      <p>
        {live ? 'Live Gmail test' : 'Synthetic replay'} · {messages.length} emails · {ids.length}{' '}
        jobs · {model}
      </p>
      {live ? (
        <p role="status">
          {data.running ? 'Scoring received mail…' : 'Matching complete'} · Corrections affect only
          these test histories. Original scores stay unchanged.
        </p>
      ) : (
        <div>
          <button disabled={data.running || replay.isPending} onClick={() => replay.mutate()}>
            {data.running ? 'Local evaluation running…' : 'Rerun six comparisons'}
          </button>
          {replay.isError && (
            <p role="alert">Could not start the replay. Check for another active evaluation.</p>
          )}
          {data.failure && (
            <p role="alert">
              Local evaluation stopped ({data.failure}). Showing the last saved results.
            </p>
          )}
        </div>
      )}
      <div className="hl-metrics">
        <div>
          <strong>
            {score.correct}/{score.queries}
          </strong>
          Correct links
        </div>
        <div>
          <strong>{score.wrong}</strong>Incorrect links
        </div>
        <div>
          <strong>{messages.filter((m) => m.manual).length}</strong>Manual decisions
        </div>
        <button onClick={() => setFocus('review')}>
          <strong>{pending.length}</strong>Review queue →
        </button>
      </div>
      {!live && (
        <details className="hl-score">
          <summary>Compare matching methods</summary>
          <p>
            Original replay scores exclude manual changes. Local embedding took{' '}
            {data.embedding_seconds.toFixed(2)} s separately. Model calls cover unresolved matches
            only.
          </p>
          <div>
            <table>
              <thead>
                <tr>
                  {['Method', 'Top 4', 'Correct', 'Wrong', 'Review', 'Calls', 'Seconds'].map(
                    (h) => (
                      <th key={h}>{h}</th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {Object.entries(scores).map(([name, r]) => (
                  <tr key={name}>
                    <th>{name}</th>
                    <td>{r.retrieved}</td>
                    <td>{r.correct}</td>
                    <td>{r.wrong}</td>
                    <td>{r.review}</td>
                    <td>{r.calls}</td>
                    <td>{r.seconds.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <div className="hl-filters">
        <input
          type="search"
          value={filter}
          placeholder="Search company or role"
          aria-label="Search histories"
          onChange={(e) => {
            setFilter(e.target.value)
            setFocus('')
          }}
        />
        <select
          value={stage}
          aria-label="Latest event"
          onChange={(e) => {
            setStage(e.target.value)
            setFocus('')
          }}
        >
          <option value="">All latest events</option>
          {[...new Set(grouped.map((item) => item.rows.at(-1)?.event))].sort().map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </div>
      {save.isError ? (
        <p role="alert">
          Unable to save.{' '}
          <button
            onClick={() => {
              save.reset()
              void refetch()
            }}
          >
            Refresh histories
          </button>
        </p>
      ) : (
        <div role="status">{status}</div>
      )}
      <div className="hl-columns">
        <aside aria-label="Job histories">
          {list.map(({ id, rows }) => (
            <button
              key={id}
              aria-pressed={!review && id === current?.id}
              onClick={() => {
                setFocus(id)
                setStatus('')
              }}
            >
              <strong>{cards[id].company}</strong>
              {cards[id].role}
              <small>
                {rows.at(-1)?.event} · {rows.length} emails
              </small>
            </button>
          ))}
          {!list.length && <p>No matching jobs.</p>}
        </aside>
        <section aria-label="Email timeline" className="hl-detail">
          <h2>
            {review ? 'Review queue' : current ? cards[current.id].company : 'No job selected'}
          </h2>
          {review ? (
            <p>
              {pending.length
                ? 'Choose a job after checking each message.'
                : 'All messages assigned.'}
            </p>
          ) : (
            current && (
              <p>
                {cards[current.id].role} · {new Set(rows.map((r) => r.thread)).size} threads
              </p>
            )
          )}
          {rows.map((m) => (
            <article key={m.id}>
              <small>
                {m.at.slice(0, 10)} · {m.manual ? 'Manual decision' : m.reason}
              </small>
              <h3>{m.event}</h3>
              {m.label && <small>Qwen classification · {m.label.replaceAll('_', ' ')}</small>}
              <details open={review}>
                <summary>{m.subject}</summary>
                <p>{m.body}</p>
              </details>
              {!m.seed && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    const target = new FormData(e.currentTarget).get('target') as string
                    if ((target || null) !== m.assigned)
                      save.mutate({ message: m.id, target: target || null })
                  }}
                >
                  <select
                    key={m.assigned}
                    name="target"
                    aria-label={'Assignment for ' + m.subject}
                    defaultValue={m.assigned ?? ''}
                  >
                    <option value="">Leave for review</option>
                    <optgroup label="Retrieved candidates">
                      {m.candidates.map((id) => (
                        <option key={id} value={id}>
                          {title(id)}
                        </option>
                      ))}
                    </optgroup>
                    <optgroup label="Other jobs">
                      {ids
                        .filter((id) => !m.candidates.includes(id))
                        .map((id) => (
                          <option key={id} value={id}>
                            {title(id)}
                          </option>
                        ))}
                    </optgroup>
                  </select>
                  <button disabled={save.isPending}>Save</button>
                  {m.manual && (
                    <button
                      type="button"
                      disabled={save.isPending}
                      onClick={() => save.mutate({ message: m.id, target: m.selected })}
                    >
                      {live ? 'Reset to live result' : 'Reset to replay'}
                    </button>
                  )}
                </form>
              )}
            </article>
          ))}
        </section>
      </div>
    </section>
  )
}
