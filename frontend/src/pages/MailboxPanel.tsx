import { ArrowRight, Inbox, ShieldCheck } from 'lucide-react'
import InboxProgress from './InboxProgress'
import { Link } from 'react-router-dom'
import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import type { components } from '../lib/schema'

type Mailbox = components['schemas']['Status']
type Action = components['schemas']['ActionEnum'] | 'connect'

export default function MailboxPanel({
  csrf,
  owner,
  automatic,
}: {
  csrf: string
  owner: string
  automatic: boolean
}) {
  const [days, setDays] = useState(import.meta.env.VITE_SHADOW === '1' ? 1 : 7)
  const [notice, setNotice] = useState(
    new URLSearchParams(window.location.search).get('gmail') === 'failed'
      ? 'Google connection failed or was cancelled. Try again with your test account.'
      : '',
  )
  const mailbox = useQuery({
    queryKey: ['mailbox', owner],
    queryFn: async ({ signal }): Promise<Mailbox | null> => {
      const response = await fetch('/api/v1/mailbox/', { signal })
      if (!response.ok) throw new Error('Could not load mailbox')
      return response.status === 204 ? null : response.json()
    },
    refetchInterval: (query) => {
      const activity = query.state.data?.sync_activity
      return activity === 'queued' || activity === 'running' || query.state.data?.analyzing
        ? 4000
        : 15000
    },
  })
  const change = useMutation({
    mutationFn: async (action: Action) => {
      setNotice('')
      const connecting = action === 'connect'
      const response = await fetch(connecting ? '/api/v1/mailbox/connect/' : '/api/v1/mailbox/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify(connecting ? { days } : { action }),
      })
      if (!response.ok) {
        if (response.status === 409 && connecting)
          throw new Error('Use the configured localhost address to connect Gmail.')
        if (response.status === 503) {
          const detail = await response.json()
          throw new Error(
            detail.code === 'disable_debug'
              ? 'Start Kairo with debugging off to connect Gmail.'
              : 'Google credentials are unavailable on this server.',
          )
        }
        throw new Error('Could not update your connection. Refresh and try again.')
      }
      if (connecting) {
        const result: components['schemas']['Link'] = await response.json()
        window.location.assign(result.url)
        return
      }
      if (response.status === 202)
        setNotice(
          'Disconnected locally. Remove Kairo access in your Google Account to finish revocation.',
        )
      await mailbox.refetch()
    },
  })
  const box = mailbox.data
  const active = box?.state === 'active'
  const requestingSync = change.isPending && change.variables === 'sync'
  const activity = box?.sync_activity
  const button = (action: Action, label: string) => (
    <button type="button" disabled={change.isPending} onClick={() => change.mutate(action)}>
      {label}
    </button>
  )

  return (
    <section className="card mailbox" aria-labelledby="gmail-title">
      <h2 id="gmail-title">Inbox activity</h2>
      {mailbox.isPending && <p>Checking connection…</p>}
      {mailbox.isError && <p role="alert">Could not load mailbox status.</p>}
      {notice && <p role="status">{notice}</p>}
      {change.isError && <p role="alert">{change.error.message}</p>}
      {box && (
        <>
          <InboxProgress box={box} />
          {activity === 'delayed' && active && (
            <p role="status">
              Sync is taking longer than usual.{' '}
              {box.auto_workers
                ? 'Kairo will check the workers automatically.'
                : 'Check the sync worker for this account.'}
            </p>
          )}
          {box.failures > 0 && (
            <p role="alert">{box.failures} failed jobs. Some results may be missing.</p>
          )}
          {box.recovering_history && <p role="status">Rechecking Gmail after a gap in its history.</p>}
          {box.error && <p role="status">Sync status · {box.error.replaceAll('_', ' ')}</p>}
          <div className="inbox-controls">
            {box.state === 'paused' && button('resume', 'Resume sync')}
            {active &&
              box.automation_paused &&
              box.shadow_enabled &&
              button('resume_automation', 'Resume analysis')}
            {active && button('sync', requestingSync ? 'Requesting…' : 'Sync now')}
            {box.shadow_enabled && active && (
              <Link to="/gmail-preview">
                Manage tracking <ArrowRight size={16} />
              </Link>
            )}
          </div>
          <details className="inbox-details">
            <summary>Sync details and connection controls</summary>
            <p>
              {box.counts.unavailable ?? 0} unavailable · {box.counts.unsupported ?? 0} unsupported ·{' '}
              {box.counts.unrelated ?? 0} filtered · {box.counts.excluded ?? 0} excluded
            </p>
            <p>
              Discovery · {box.stage} · {box.parsing} parsing · {box.analyzing} analyzing
            </p>
            {box.last_success && (
              <p>Last successful sync · {new Date(box.last_success).toLocaleString()}</p>
            )}
            {active && box.watch_expires && (
              <p>Gmail watch expires {new Date(box.watch_expires).toLocaleString()}</p>
            )}
            {Object.keys(box.shadow_counts).length > 0 && (
              <ul>
                {Object.entries(box.shadow_counts)
                  .sort()
                  .map(([label, count]) => (
                    <li key={label}>
                      {label.replaceAll('_', ' ')} · {count}
                    </li>
                  ))}
              </ul>
            )}
            <div className="mailbox-actions">
              {active && button('pause', 'Pause sync')}
              {active &&
                box.shadow_enabled &&
                !box.automation_paused &&
                button('pause_automation', 'Pause analysis')}
              <button
                disabled={change.isPending}
                type="button"
                onClick={() => {
                  if (
                    window.confirm(
                      'Stop syncing and remove Kairo’s Google access? Previously discovered references will remain.',
                    )
                  )
                    change.mutate('disconnect')
                }}
              >
                Disconnect
              </button>
            </div>
          </details>
        </>
      )}
      {(box === null || box?.state === 'revoked') && (
        <>
          {box === null && (
            <div className="inbox-hero">
              <div>
                <span className="inbox-kicker">
                  <ShieldCheck size={17} /> Read-only Gmail access
                </span>
                <h3>Connect your inbox</h3>
                <p>Find job applications, interviews and offers in your email.</p>
              </div>
              <Inbox className="inbox-empty-icon" aria-hidden="true" />
            </div>
          )}
          <div className="inbox-connect">
            {box === null && (
              <label>
                Start with
                <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
                  {[1, 7, 30, 60, 90].map((n) => (
                    <option key={n} value={n}>
                      {n === 1 ? 'The past day' : 'The past ' + n + ' days'}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {button('connect', box ? 'Reconnect Gmail' : 'Connect Gmail')}
          </div>
          <p className="inbox-disclosure">
            {automatic
              ? 'Local AI analyzes your selected history and new mail. New connections automatically create and update job cards, including appointment and offer details. Reconnecting keeps your previous import window. Check tracking and pause settings after reconnecting.'
              : import.meta.env.VITE_SHADOW === '1'
                ? 'Local AI analyzes new and imported mail. Turn on tracking to update cards.'
                : 'This setup syncs messages without AI analysis.'}
          </p>
          <details className="inbox-details">
            <summary>What Kairo can access</summary>
            <p>
              Kairo reads Gmail, including sent and archived mail, and may reread related threads. It
              processes bodies in memory and stores message references and results locally. Sync
              continues after sign-out. You can pause or disconnect at any time.
            </p>
          </details>
        </>
      )}
    </section>
  )
}
