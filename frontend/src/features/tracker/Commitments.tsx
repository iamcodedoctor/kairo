import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { CalendarDays, CheckSquare, Wallet } from 'lucide-react'
import type { components } from '../../lib/schema'
import { apiGet } from '../../lib/api'
import { useTracker } from './data'

type Panel = components['schemas']['Panel']
type Entry = components['schemas']['Current']
type Data = Omit<Entry['data'], 'wording'> & { wording?: string }
const states = {
  appointment: ['Tentative', 'Confirmed', 'Canceled', 'Completed'],
  task: ['Outstanding', 'Completed', 'Dismissed', 'Canceled'],
  terms: ['Expectation', 'Budget', 'Offer', 'Counteroffer', 'Agreed terms', 'Accepted'],
}
const names = { appointment: 'Appointment', task: 'Task', terms: 'Compensation' }
const icons = { appointment: CalendarDays, task: CheckSquare, terms: Wallet }
function describe(d: Data) {
  if (d.kind === 'terms')
    return [
      d.component,
      d.currency,
      d.low ? d.low + (d.high ? '–' + d.high : '') : 'Amount unknown',
      d.period && 'per ' + d.period,
      d.conditions,
    ]
      .filter(Boolean)
      .join(' · ')
  return (
    [
      d.start,
      d.end && 'to ' + d.end,
      d.zone,
      d.end_zone && d.end_zone !== d.zone && d.end_zone,
      d.round && 'Round ' + d.round,
      d.format,
      d.location,
      d.alternatives?.join(' or '),
      d.continuing && 'Continues after closure',
    ]
      .filter(Boolean)
      .join(' · ') || (d.kind === 'task' ? 'No deadline' : 'Time unknown')
  )
}
function readable(value: string, zone: string) {
  return (
    new Date(value).toLocaleString(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone: zone,
    }) +
    ' ' +
    zone
  )
}

export default function Commitments({
  id,
  disabled,
  close,
}: {
  id: string
  disabled: boolean
  close: () => void
}) {
  const { owner, csrf, refresh } = useTracker()
  const path = '/applications/' + id + '/commitments/'
  const query = useQuery({
    queryKey: ['commitments', owner, id],
    queryFn: ({ signal }) => apiGet<Panel>(path, signal),
    staleTime: 0,
  })
  const [draft, setDraft] = useState<{ data: Data; revision?: string }>()
  const save = useMutation({
    mutationFn: async (change: { data: Data; revision?: string }) => {
      const panel = query.data!
      async function send(commit: boolean) {
        const res = await fetch('/api/v1' + path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
          body: JSON.stringify({ ...change, version: panel.version, commit }),
        })
        if (res.status === 409)
          throw new Error('This record changed. Reopen it and check the latest revision.')
        if (!res.ok) throw new Error('Could not save. Check the fields, amounts and meeting link.')
        return res.json() as Promise<Panel>
      }
      const preview = await send(false)
      const entry = preview.entries.find((e) => !panel.entries.some((old) => old.id === e.id))
      if (!entry) throw new Error('A newer revision takes precedence. Check the timeline.')
      const summary = [
        entry.data.title + ' · ' + entry.status,
        describe(entry.data),
        entry.issue,
        entry.instant && readable(entry.instant, preview.zone),
        entry.reminders.length
          ? 'Reminder times · ' + entry.reminders.map((t) => readable(t, preview.zone)).join(', ')
          : 'No reminder scheduled',
        'Save this revision?',
      ]
        .filter(Boolean)
        .join('\n')
      if (!window.confirm(summary)) return false
      await send(true)
      return true
    },
    onSuccess: (changed) => {
      if (changed) {
        refresh()
        close()
      }
    },
  })
  if (query.isPending) return <small>Loading commitments…</small>
  if (query.isError)
    return (
      <button type="button" onClick={() => query.refetch()}>
        Retry commitments
      </button>
    )
  const panel = query.data
  const d = draft?.data
  const field = (key: keyof Data, label: string, hint = '') => (
    <label>
      {label}
      <input
        value={String(d?.[key] ?? '')}
        placeholder={hint}
        onChange={(e) => setDraft({ ...draft, data: { ...d!, [key]: e.target.value } })}
      />
    </label>
  )
  return (
    <section className="commitments">
      <h3>Appointments, tasks and pay</h3>
      <fieldset
        disabled={disabled || save.isPending}
        onChange={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && e.target instanceof HTMLInputElement) e.preventDefault()
        }}
      >
        {panel.entries.map((entry) => {
          const data = entry.data
          const Icon = icons[data.kind]
          return (
            <article
              key={entry.id}
              className={entry.issue || entry.status === 'Overdue' ? 'needs-attention' : ''}
            >
              <header>
                <Icon size={16} />
                <strong>{data.title}</strong>
                <span>{entry.status}</span>
              </header>
              {entry.issue && <p role="status">{entry.issue}</p>}
              {entry.instant && <p>{readable(entry.instant, panel.zone)}</p>}
              <p>{describe(data)}</p>
              {data.requester && <small>From {data.requester}</small>}
              {data.link && URL.canParse(data.link) && (
                <a href={data.link} target="_blank" rel="noreferrer">
                  Unverified meeting link · {new URL(data.link).hostname}
                </a>
              )}
              {entry.reminders.length > 0 && (
                <small>
                  Reminder times · {entry.reminders.map((t) => readable(t, panel.zone)).join(', ')}
                </small>
              )}
              <details>
                <summary>Revision history ({entry.history.length})</summary>
                {entry.history
                  .slice()
                  .reverse()
                  .map((h) => (
                    <p key={h.id}>
                      <strong>
                        {h.id === entry.id ? 'Current' : 'Prior'} · {h.manual ? 'Manual' : 'Email'}{' '}
                        · {h.data.status}
                      </strong>
                      <br />
                      {readable(h.effective, panel.zone)}
                      <br />
                      {h.data.wording || describe(h.data)}
                      {h.data.requester && <small>{h.data.requester}</small>}
                    </p>
                  ))}
              </details>
              <div className="commit-actions">
                <button
                  type="button"
                  onClick={() => {
                    save.reset()
                    setDraft({ revision: entry.id, data })
                  }}
                >
                  Edit {names[data.kind].toLowerCase()}
                </button>
                {data.kind === 'task' &&
                  (data.status === 'Outstanding'
                    ? ['Completed', 'Dismissed']
                    : ['Outstanding']
                  ).map((status) => (
                    <button
                      key={status}
                      type="button"
                      onClick={() => save.mutate({ revision: entry.id, data: { ...data, status } })}
                    >
                      {status === 'Completed'
                        ? 'Complete'
                        : status === 'Dismissed'
                          ? 'Dismiss'
                          : 'Reopen'}
                    </button>
                  ))}
              </div>
            </article>
          )
        })}
        {!draft && (
          <div className="commit-actions">
            {(Object.keys(states) as Data['kind'][]).map((kind) => (
              <button
                key={kind}
                type="button"
                onClick={() => {
                  save.reset()
                  setDraft({ data: { kind, status: states[kind][0], title: '' } })
                }}
              >
                + {names[kind]}
              </button>
            ))}
          </div>
        )}
        {d && (
          <article className="commit-editor">
            <h4>
              {draft.revision ? 'Edit' : 'Add'} {names[d.kind].toLowerCase()}
            </h4>
            {field('title', 'Title')}
            <label>
              Status
              <select
                value={d.status}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    data: {
                      ...d,
                      status: e.target.value,
                      alternatives: e.target.value === 'Tentative' ? d.alternatives : undefined,
                    },
                  })
                }
              >
                {states[d.kind].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            {d.kind !== 'terms' && (
              <>
                {field(
                  'start',
                  d.kind === 'task' ? 'Due date or time' : 'Start time',
                  '2027-01-30T14:00',
                )}
                {field('zone', 'Source time zone', 'Asia/Kolkata or UTC')}
                {d.kind === 'appointment' && (
                  <>
                    {field('end', 'End time', 'Optional')}
                    {field('end_zone', 'End time zone', 'Same as start')}
                    {d.status === 'Tentative' && (
                      <label>
                        Alternative times, one per line
                        <textarea
                          value={d.alternatives?.join('\n') ?? ''}
                          onChange={(e) =>
                            setDraft({
                              ...draft,
                              data: { ...d, alternatives: e.target.value.split('\n') },
                            })
                          }
                        />
                      </label>
                    )}
                    <div className="paired">
                      {field('round', 'Round')}
                      {field('format', 'Format')}
                    </div>
                    {field('location', 'Location')}
                    {field('link', 'Meeting link', 'https://')}
                  </>
                )}
                {d.kind === 'task' && (
                  <label className="keep-task">
                    <input
                      type="checkbox"
                      checked={!!d.continuing}
                      onChange={(e) =>
                        setDraft({ ...draft, data: { ...d, continuing: e.target.checked } })
                      }
                    />
                    Continue after application closure
                  </label>
                )}
              </>
            )}
            {d.kind === 'terms' && (
              <>
                {field('component', 'Component', 'Base, equity, bonus…')}
                <div className="paired">
                  {field('currency', 'Currency', 'USD')}
                  {field('period', 'Period', 'year')}
                </div>
                <div className="paired">
                  {field('low', 'Amount or minimum')}
                  {field('high', 'Maximum')}
                </div>
                {field('conditions', 'Conditions and wording')}
              </>
            )}
            {field('requester', 'Requested or stated by')}
            <div className="commit-actions">
              <button
                type="button"
                onClick={() => {
                  save.reset()
                  setDraft(undefined)
                }}
              >
                Cancel edit
              </button>
              <button
                type="button"
                className="primary"
                disabled={!d.title.trim()}
                onClick={() => save.mutate(draft)}
              >
                Preview revision
              </button>
            </div>
          </article>
        )}
        {save.isError && <p role="alert">{save.error.message}</p>}
      </fieldset>
      {disabled && (
        <small>Save application changes or restore the record before editing commitments.</small>
      )}
    </section>
  )
}
