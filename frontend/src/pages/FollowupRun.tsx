import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Send, MailCheck, GitMerge, Clock3 } from 'lucide-react'
import './FollowupRun.css'

type Row = {
  subject: string
  body: string
  expected: string
  actual: string
  label: string | null
  reason: string
  verdict: string
  reply: boolean
  seconds: number | null
}
export type Run = { rows: Row[]; duplicates: number; waiting: boolean; issue: string }
type Props = {
  run: Run
  sender: string
  recipient: string
  connected: boolean
  total: number
  sent: number
  status: string
  marker: string
  acknowledged: number
  failed: boolean
  busy: boolean
  act: (a: string) => void
}

export default function FollowupRun({
  run,
  sender,
  recipient,
  connected,
  total,
  sent,
  status,
  marker,
  acknowledged,
  failed,
  busy,
  act,
}: Props) {
  const [find, setFind] = useState('')
  const [filter, setFilter] = useState('')
  const count = (name: string) => run.rows.filter((r) => r.verdict === name).length
  const correct = count('Correct'),
    wrong = count('Incorrect'),
    review = count('Review')
  const scored = correct + wrong + review,
    received = scored + count('Received')
  const replies = run.rows.filter((r) => r.reply).length
  const finished = scored === total && status === 'complete'
  const ready = status === 'idle' || status === 'reauthorize'
  const times = run.rows
    .flatMap((r) => (r.seconds === null ? [] : [r.seconds]))
    .sort((a, b) => a - b)
  const rows = run.rows
    .map((r, i) => ({ ...r, i }))
    .filter(
      (r) =>
        (!filter || filter === r.verdict) &&
        [r.subject, r.expected, r.actual]
          .join(' ')
          .toLowerCase()
          .includes(find.trim().toLowerCase()),
    )
  const button = (name: string, action: string, blocked = false) => (
    <button disabled={blocked || busy} onClick={() => act(action)}>
      {name}
    </button>
  )
  return (
    <section className="flight">
      <header>
        <div>
          <Link to="/settings">Mailbox settings</Link>
          <h1>Follow-up test</h1>
          <p>
            {new Set(run.rows.map((r) => r.expected)).size} job histories · {total - replies} new
            threads · {replies} replies
          </p>
        </div>
        <strong className="fl-state" role="status">
          {!connected
            ? 'Reconnect Gmail'
            : finished
              ? 'Scoring complete'
              : status === 'complete'
                ? 'Waiting for results'
                : ready
                  ? 'Authorization required'
                  : status === 'paused'
                    ? 'Paused'
                    : status === 'uncertain'
                      ? 'Check delivery'
                      : run.waiting
                        ? 'Waiting for parent email'
                        : 'Sending'}
        </strong>
      </header>
      {scored>0&&import.meta.env.VITE_FOLLOWUPS==="1"&&<Link className="mail-bridge" to="/mailbox-test/history"><strong>Explore Gmail job histories →</strong><span>{scored}/{total} processed · {review} unassigned · {wrong} incorrect</span></Link>}
      <section className="fl-launch">
        <div className="fl-route">
          <div>
            <small>Sender</small>
            <strong>{sender}</strong>
          </div>
          <ArrowRight aria-hidden />
          <div>
            <small>Test inbox · read only</small>
            <strong>{recipient}</strong>
          </div>
        </div>
        <progress aria-label="Gmail accepted" value={sent} max={total} />
        {!connected && <p>Connect the test inbox in Settings to continue.</p>}
        {failed && (
          <p role="alert">
            Request failed. Check the connection and selected Google account before retrying.
          </p>
        )}
        {run.issue && <p role="alert">Scoring delayed ({run.issue}). The worker will retry.</p>}
        {run.waiting && status === 'running' && (
          <p>Checking the parent message for its reply headers. Check Spam if delivery stalls.</p>
        )}
        {ready && (
          <div className="fl-action">
            <p>
              Google approval starts delivery to the test inbox about every five seconds. Closing
              this tab won’t stop sending. Use Pause to stop after the current message.
            </p>
            {button(
              status === 'idle'
                ? 'Authorize and send 78 emails'
                : 'Authorize remaining ' + (total - sent),
              'authorize',
              !connected || (failed && !sender),
            )}
          </div>
        )}
        {['running', 'sending'].includes(status) && button('Pause after current email', 'pause')}
        {status === 'paused' && button('Resume delivery', 'resume', !connected)}
        {status === 'uncertain' && (
          <>
            <p>
              Check the sender’s Sent folder for <code>{marker}</code> before retrying. A retry can
              send a duplicate.
            </p>
            {button('Verified sent', 'delivered')} {button('Verified missing', 'retry')}
          </>
        )}
      </section>
      <div className="fl-stats">
        {[
          [Send, 'Accepted', sent],
          [MailCheck, 'Inbox verified', received],
          [GitMerge, 'Correct links', correct],
          [Clock3, 'Needs review', review],
        ].map(([Icon, name, n]) => {
          const I = Icon as typeof Send
          return (
            <div key={String(name)}>
              <small>
                <I size={16} />
                {String(name)}
              </small>
              <b>{String(n)}</b> / {total}
            </div>
          )
        })}
      </div>
      <section className="fl-measure">
        <h2>Live matching</h2>
        <p>
          {scored} scored · {wrong} incorrect · {run.duplicates} duplicates · {acknowledged} Pub/Sub
          acknowledgments
        </p>
        <p>
          Link precision{' '}
          {correct + wrong ? ((100 * correct) / (correct + wrong)).toFixed(1) + '%' : '—'} · Send to
          score p95 {times.length ? times[Math.ceil(0.95 * times.length) - 1] + ' s' : '—'}
        </p>
        <small>
          Qwen3 8B v2 classifies mail. Rules and EmbeddingGemma retrieve histories. GPT-OSS 20B
          handles unresolved links. One notification can cover several mailbox changes.
        </small>
      </section>
      <div className="fl-filters">
        <input
          aria-label="Search emails"
          type="search"
          placeholder="Search by company, role or subject"
          value={find}
          onChange={(e) => setFind(e.target.value)}
        />
        <select
          value={filter}
          aria-label="Delivery or match status"
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="">All messages</option>
          {['Queued', 'Sent', 'Received', 'Correct', 'Review', 'Incorrect'].map((s) => (
            <option key={s} value={s}>
              {s} ({count(s)})
            </option>
          ))}
        </select>
      </div>
      <section className="fl-list">
        {!rows.length && <p>No matching emails.</p>}
        {rows.map((r) => (
          <details key={r.i}>
            <summary>
              <small>{String(r.i + 1).padStart(2, '0')}</small>
              <div>
                <strong>{r.subject}</strong>
                <small>
                  {r.reply ? 'Reply' : 'New thread'} · {r.expected}
                </small>
              </div>
              <b data-result={r.verdict}>{r.verdict}</b>
            </summary>
            <div>
              {r.label && (
                <p>
                  Qwen · {r.label} · {r.seconds}s<br />
                  Matched job · {r.actual || 'Unassigned'}
                  <br />
                  {r.reason}
                </p>
              )}
              <p>{r.body}</p>
            </div>
          </details>
        ))}
      </section>
    </section>
  )
}
