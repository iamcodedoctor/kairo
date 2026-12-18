import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import type { components } from '../lib/schema'

type Mailbox = components['schemas']['Status']
type Action = components['schemas']['ActionEnum'] | 'connect'

export default function MailboxPanel({ csrf, owner }: { csrf: string, owner: string }) {
  const [days, setDays] = useState(7)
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
    refetchInterval: 15000,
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
        if (response.status === 409 && connecting) throw new Error('Use the configured localhost address to connect Gmail.')
        if (response.status === 503) {
          const detail = await response.json()
          throw new Error(detail.code === 'disable_debug' ? 'Start Kairo with debugging off to connect Gmail.' : 'Google credentials are unavailable on this server.')
        }
        throw new Error('Could not update your connection. Refresh and try again.')
      }
      if (connecting) {
        const result: components['schemas']['Link'] = await response.json()
        window.location.assign(result.url)
        return
      }
      if (response.status === 202) setNotice('Disconnected locally. Remove Kairo access in your Google Account to finish revocation.')
      await mailbox.refetch()
    },
  })
  const box = mailbox.data
  const active = box?.state === 'active'
  const button = (action: Action, label: string) => (
    <button type="button" disabled={change.isPending} onClick={() => change.mutate(action)}>{label}</button>
  )

  return (
    <section className="card mailbox" aria-labelledby="gmail-title">
      <h2 id="gmail-title">Gmail</h2>
      {mailbox.isPending && <p>Checking connection…</p>}
      {mailbox.isError && <p role="alert">Could not load mailbox status.</p>}
      {notice && <p role="status">{notice}</p>}
      {change.isError && <p role="alert">{change.error.message}</p>}
      {box && <>
        <strong>{active ? 'Connected' : box.state === 'paused' ? 'Ingestion paused' : 'Reconnect required'}</strong>
        <p>Last successful discovery · {box.last_success ? new Date(box.last_success).toLocaleString() : 'No completed sync yet'}</p>
        <p>Import starts {new Date(box.start).toLocaleString()} · {box.stage}</p>
        <p>{box.counts.ready ?? 0} parsed · {box.counts.pending ?? 0} pending · {box.failures} failed jobs</p>
        <p>{box.counts.unavailable ?? 0} unavailable · {box.counts.unsupported ?? 0} unsupported · {box.counts.unrelated ?? 0} unrelated</p>
        {box.shadow_enabled && <p role="status">Local AI shadow mode · {box.automation_paused ? 'Paused' : 'Qwen3 8B'} · No application changes</p>}
        {Object.keys(box.shadow_counts).length > 0 && <details>
          <summary>Shadow classifications ({Object.values(box.shadow_counts).reduce((sum, n) => sum + n, 0)})</summary>
          <ul>{Object.entries(box.shadow_counts).sort().map(([label, count]) =>
            <li key={label}>{label.replaceAll('_', ' ')} · {count}</li>)}</ul>
        </details>}
        {box.recovering_history && <p role="status">Gmail history expired. Coverage is incomplete until a full rescan finishes.</p>}
        {active && box.watch_expires && <p>Gmail watch expires {new Date(box.watch_expires).toLocaleString()}</p>}
        {box.error && <p role="status">Sync status · {box.error.replaceAll('_', ' ')}</p>}
        <div className="mailbox-actions">
          {active && button('sync', 'Sync now')}
          {active && button('pause', 'Pause ingestion')}
          {box.state === 'paused' && button('resume', 'Resume ingestion')}
          {button(box.automation_paused ? 'resume_automation' : 'pause_automation',
            box.automation_paused ? 'Resume automation' : 'Pause automation')}
          <button disabled={change.isPending} type="button" onClick={() => {
            if (window.confirm('Stop syncing and remove Kairo’s Google access? Previously discovered references will remain.')) change.mutate('disconnect')
          }}>Disconnect</button>
        </div>
      </>}
      {(box === null || box?.state === 'revoked') && <>
        <p>Choose an authorized test mailbox. Kairo reads email including sent and archived messages to discover recruitment activity. It stores message references and processes bodies in memory. Sync continues after sign-out.</p>
        <p>Kairo cannot send or modify mail. If the launcher uses --shadow, local Qwen3 8B classifies newly parsed subjects and authored text. This includes the initial import. No applications are changed.</p>
        {box === null && <label>Initial history
          <select value={days} onChange={e => setDays(Number(e.target.value))}>
            {[1, 7, 30, 60, 90].map(n => <option key={n} value={n}>{n} {n === 1 ? 'day' : 'days'}</option>)}
          </select>
        </label>}
        {button('connect', box ? 'Reconnect Gmail' : 'Connect Gmail')}
      </>}
    </section>
  )
}
