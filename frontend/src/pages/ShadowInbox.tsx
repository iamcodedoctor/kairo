import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTracker } from '../features/tracker/data'
import { apiGet } from '../lib/api'
import './HistoryPage.css'

type Entry = {
  id: string
  gmail: string
  label: string
  at: string
  target: string | null
  candidates: number
  reason: string
  model: boolean
  card: string | null
  tracking: string | null
  detail: string
  classifier: string
  primary: string
  validation: string
  unsupported: string[]
  second: string
  fallback_failed: boolean
}
type Inbox = {
  rows: Entry[]
  automatic: boolean
  completed: number
  total: number
  pending: number
  deferred: number
  paused: boolean
  tracking: boolean
  eligible: number
  unprocessed: number
}
export default function ShadowInbox() {
  const { owner, csrf, personal, refresh } = useTracker()
  const cache = useQueryClient()
  const [filter, setFilter] = useState('')
  const inbox = useQuery({
    queryKey: ['shadow-inbox', owner],
    queryFn: ({ signal }) => apiGet<Inbox>('/mailbox/shadow/', signal),
    retry: false,
    refetchInterval: 5000,
  })
  const scan = useMutation({
    mutationFn: async (action: string) => {
      const result = await fetch('/api/v1/mailbox/shadow/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ action }),
      })
      if (!result.ok) throw new Error()
      return (await result.json()) as { queued?: number }
    },
    onSuccess: () => refresh(),
    onSettled: async () => {
      await Promise.all([
        inbox.refetch(),
        cache.invalidateQueries({ queryKey: ['mailbox', owner] }),
      ])
    },
  })
  const data = inbox.data
  if (inbox.isError)
    return (
      <section>
        <h1>Gmail tracking</h1>
        {import.meta.env.VITE_FOLLOWUPS === '1' && (
          <Link className="mail-bridge" to="/mailbox-test/history">
            View completed Gmail test histories →
          </Link>
        )}
        <p>
          Connect or resume Gmail for this workspace in <Link to="/settings">Settings</Link>.
        </p>
      </section>
    )
  if (!data) return <p role="status">Checking Gmail analysis…</p>
  const automatic = data.automatic && data.tracking
  const rows = data.rows.filter(
    (r) =>
      !filter ||
      (filter === 'linked'
        ? r.card || r.target
        : filter === 'review'
          ? (r.tracking === 'Review' || (!r.card && !r.target)) && r.label !== 'unrelated'
          : r.label === 'unrelated'),
  )
  return (
    <section className="history-lab">
      <Link to="/settings">← Gmail settings</Link>
      <h1>Gmail tracking</h1>
      {import.meta.env.VITE_FOLLOWUPS === '1' && (
        <Link className="mail-bridge" to="/mailbox-test/history">
          View completed Gmail test histories →
        </Link>
      )}
      <section className="tracking-mode">
        <div>
          <small>MY APPLICATIONS</small>
          <h2>
            {data.paused
              ? 'Analysis paused'
              : data.tracking
                ? 'Automatic tracking on'
                : 'Preview only'}
          </h2>
          <p>
            Clear acknowledgments create cards. Verified follow-ups update the same history.
            Uncertain matches and outcomes go to Review. Gmail stays read-only.
          </p>
          <p>
            {data.paused
              ? data.tracking
                ? 'Resume analysis to continue tracking, including deferred messages.'
                : data.automatic ? 'Resume to analyze your selected history and new arrivals automatically.' : 'Resume analysis and track new arrivals. Earlier mail stays separate. Tracking saves job details, sender, appointments and offer terms.'
              : data.automatic
                ? data.tracking
                  ? 'Kairo analyzes the selected Gmail history and new arrivals automatically. Turning off tracking keeps existing cards.'
                  : 'Enable tracking to analyze the selected history and new arrivals locally and save job details, sender, appointments and offer terms.'
              : data.tracking
                ? 'Tracking applies to new arrivals. Turning it off keeps existing cards.'
                : 'Enable tracking to analyze new arrivals with local AI and save job details, sender, appointments and offer terms. Earlier mail stays separate.'}
          </p>
        </div>
        <div className="tracking-actions">
          {data.paused && (
            <button disabled={scan.isPending} onClick={() => scan.mutate('resume_tracking')}>
              {data.tracking ? 'Resume tracking' : 'Resume and enable tracking'}
            </button>
          )}
          {(!data.paused || data.tracking) && (
            <button
              disabled={scan.isPending}
              onClick={() => scan.mutate(data.tracking ? 'disable_tracking' : 'enable_tracking')}
            >
              {data.tracking ? 'Turn off tracking' : 'Enable automatic tracking'}
            </button>
          )}
        </div>
      </section>
      {scan.isError && (
        <p role="alert">Could not update Gmail tracking. Check the connection and retry.</p>
      )}
      <div className="hl-filters">
        <Link className="mail-bridge" onClick={personal} to="/applications">
          My applications →
        </Link>
        <Link className="mail-bridge" onClick={personal} to="/review">
          Review uncertain emails →
        </Link>
      </div>
      <div className="hl-metrics">
        <div>
          <strong>{data.completed} / {data.total}</strong>Parsed emails analyzed
        </div>
        <div>
          <strong>{data.rows.filter((r) => r.target).length}</strong>Suggested links
        </div>
        <div>
          <strong>{data.pending}</strong>Queued
        </div>
        <div>
          <strong>{data.deferred}</strong>Deferred
        </div>
      </div>
      {automatic ? (
        <div className="hl-detail" role="status">
          <h2>{data.paused ? 'Analysis paused' : 'Automatic analysis'}</h2>
          <progress aria-label="Parsed emails analyzed" max={data.total || 1} value={data.completed} />
          <p>{data.completed} of {data.total} analyzed · {data.pending} queued or processing · {data.unprocessed} awaiting scheduling</p>
          <p>Kairo checks the subject and body for matching evidence and uses local classification for other messages. EmbeddingGemma finds related records and GPT-OSS checks uncertain links.</p>
        </div>
      ) : <div className="hl-detail">
        <h2>Earlier messages</h2>
        <p>
          {data.unprocessed} parsed emails have no preview results. Live test scores are separate. A
          scan processes up to 25 of the most recent ones, including non-recruitment mail. Qwen3
          classifies locally. EmbeddingGemma retrieves candidates and GPT-OSS checks unresolved
          links.
        </p>
        <button
          disabled={data.paused || !data.unprocessed || scan.isPending}
          onClick={() => scan.mutate('scan')}
        >
          Analyze {Math.min(data.unprocessed, 25)} earlier emails
        </button>
        {scan.isSuccess && scan.data.queued !== undefined && (
          <p role="status">Queued {scan.data.queued} messages.</p>
        )}
        {data.tracking && (
          <div className="tracking-import">
            <p>
              {data.eligible} earlier recruitment or review results are available. Recheck up to 25
              against your tracker, most recent first. This can create cards and update existing
              records.
            </p>
            <button
              disabled={data.paused || !data.eligible || scan.isPending}
              onClick={() => scan.mutate('track_previous')}
            >
              Track {Math.min(25, data.eligible)} earlier results
            </button>
          </div>
        )}
      </div>}
      <div className="hl-filters">
        <h2>Latest 100 results</h2>
        <select
          aria-label="Filter analysis"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="">All results</option>
          <option value="linked">Suggested links</option>
          <option value="review">Unassigned recruitment or review</option>
          <option value="unrelated">Unrelated mail</option>
        </select>
      </div>
      <section className="hl-detail">
        {!rows.length && <p>No results in this view yet.</p>}
        {rows.map((r) => (
          <article key={r.id}>
            <small>{new Date(r.at).toLocaleString()} · {r.classifier === 'confirmed_notice' ? 'Subject and body agree' : r.classifier || 'Local analysis'}</small>
            {r.primary && <p>First prediction · {r.primary}{r.second && ' · Second opinion · ' + r.second}</p>}
            {r.fallback_failed && <p>Second opinion unavailable</p>}
            {r.validation && <p>{r.validation.replaceAll('_', ' ')}{r.unsupported.length > 0 && ' · ' + r.unsupported.join(', ')}</p>}
            <h3>{r.label.replaceAll('_', ' ')}</h3>
            {r.tracking && (
              <p>
                <strong>{r.tracking}</strong> {r.detail}
              </p>
            )}
            {r.card ? (
              <Link onClick={personal} to={'/applications?card=' + r.card}>
                Open application →
              </Link>
            ) : r.tracking === 'Review' ? (
              <Link onClick={personal} to="/review">
                Review this message →
              </Link>
            ) : (
              r.target && <strong>{r.target}</strong>
            )}
            <p>
              {r.reason.replaceAll('_', ' ')}
              {r.candidates ? ' · ' + r.candidates + ' histories checked' : ''}
              {r.model ? ' · GPT-OSS 20B' : ''}
            </p>
            <a
              target="_blank"
              rel="noreferrer"
              href={'https://mail.google.com/mail/u/0/#all/' + encodeURIComponent(r.gmail)}
            >
              Open source in Gmail ↗
            </a>
          </article>
        ))}
      </section>
    </section>
  )
}
