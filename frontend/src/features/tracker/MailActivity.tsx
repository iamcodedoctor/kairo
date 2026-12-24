import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import type { components } from '../../lib/schema'
import { dateText, useTracker } from './data'

type Claim = components['schemas']['Claim']
type Decision = components['schemas']['Decision']
type Impact = components['schemas']['Impact']

export function MailActivity({
  claim,
  disabled,
  close,
}: {
  claim: Claim
  disabled?: boolean
  close?: () => void
}) {
  const { items, csrf, refresh, stages, claims, opportunities } = useTracker()
  const [target, setTarget] = useState('')
  const choices = items.filter(
    (i) => (i.timeline_managed || !claim.demo) && !i.archived && i.id !== claim.application_id,
  )
  const [edit, setEdit] = useState<Decision['corrected_stage']>()
  const [selected, setSelected] = useState<string[]>([])
  const siblings = claims.filter(
    (c) => claim.application_id && c.application_id === claim.application_id && c.id !== claim.id,
  )
  const source = items.find((i) => i.id === claim.application_id)
  const mergeable =
    source &&
    choices.some(
      (i) =>
        i.id === target &&
        i.company.toLowerCase() === source.company.toLowerCase() &&
        i.role.toLowerCase() === source.role.toLowerCase(),
    )
  const investigate = useMutation({
    mutationFn: async (action: 'recheck' | 'earlier') => {
      const response = await fetch('/api/v1/mailbox/shadow/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ action, event: claim.id }),
      })
      if (!response.ok) throw new Error()
      return response.json() as Promise<{
        tracking?: string
        earlier?: { id: string; at: string; same_thread: boolean }[]
      }>
    },
    onSuccess: (result) => {
      if (result.tracking === 'Recorded') {
        refresh()
        close?.()
      }
    },
  })
  const decision = useMutation({
    mutationFn: async (operation: Decision['operation']) => {
      const body: Decision = { operation, version: claim.version }
      if (['approve', 'assign', 'merge'].includes(operation)) body.target = target
      if (operation === 'split') body.selected = selected
      if (operation === 'edit') {
        body.target = claim.application_id ?? target
        body.corrected_stage = edit
      }
      async function send(payload: Decision) {
        const response = await fetch('/api/v1/applications/events/' + claim.id + '/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
          body: JSON.stringify(payload),
        })
        if (!response.ok)
          throw new Error(
            response.status === 409
              ? 'This change conflicts with the current timeline. Refresh and check the record.'
              : 'Could not update this email. Please retry.',
          )
        return response.json() as Promise<Impact>
      }
      const impact = await send(body)
      const prompt =
        operation === 'merge'
          ? 'Move all evidence into the selected record and hide the original?'
          : 'Apply this change?'
      if (!window.confirm([prompt, ...impact.changes].join('\n'))) return false
      await send({ ...body, versions: impact.versions })
      return true
    },
    onSuccess: (changed) => {
      if (changed) {
        refresh()
        close?.()
      }
    },
  })
  return (
    <details className="mail-activity">
      <summary>
        {claim.company || claim.recruiter || 'Unknown sender'} ·{' '}
        {claim.family === 'screening' && claim.stage === 'Acknowledged' ? 'Initial screening' : claim.stage} · {claim.reason || claim.identifier || (claim.demo?'Synthetic email':'Gmail')} ·{' '}
        {dateText(claim.effective)}
      </summary>
      <p>
        {!claim.available
          ? 'Original message unavailable'
          : claim.body ||
            [claim.role, claim.company].filter(Boolean).join(' · ') ||
            'No excerpt available'}
      </p>
      <small>
        {claim.demo ? 'Synthetic message' : 'Gmail message'} {claim.message} · Thread{' '}
        {claim.thread || 'unknown'} · Revision {claim.revision}
      </small>
      <small>
        {claim.family} · Received {dateText(claim.received)} ·{' '}
        {claim.version > 1 ? 'Manually reviewed' : 'Automatic interpretation'}
      </small>
      {claim.agency && <small>Agency · {claim.agency}</small>}
      {claim.recruiter && <small>Recruiter · {claim.recruiter}</small>}
      {claim.requisition && <small>Requisition · {claim.requisition}</small>}
      {claim.gmail && (
        <a href={claim.gmail} target="_blank" rel="noreferrer">
          Open original in Gmail
        </a>
      )}
      {claim.gmail && !claim.dismissed && (
        <section aria-label="Gmail evidence">
          {claim.version === 1 && !claim.application_id && claim.stage === 'Review' && (
            <button type="button" disabled={disabled || investigate.isPending || decision.isPending}
              onClick={() => investigate.mutate('recheck')}>
              Recheck and track if confirmed
            </button>
          )}
          {claim.recruiter && (
            <button type="button" disabled={investigate.isPending}
              onClick={() => investigate.mutate('earlier')}>
              Find earlier Gmail from this sender (90 days)
            </button>
          )}
          {investigate.isPending && <p role="status">Checking Gmail…</p>}
          {investigate.isError && <p role="alert">Check your Gmail connection and tracking settings, then refresh.</p>}
          {investigate.data?.tracking === 'Review' && <p role="status">Still needs review. No changes made.</p>}
          {investigate.data?.earlier && (
            <div>
              <p>Up to 10 earlier messages, including dates outside your import window. Nothing is imported.</p>
              {!investigate.data.earlier.length && <p>No earlier messages found.</p>}
              {investigate.data.earlier.map((m) => (
                <p key={m.id}>
                  <a href={'https://mail.google.com/mail/#all/' + m.id} target="_blank" rel="noreferrer">
                    {new Date(m.at).toLocaleString()} · {m.same_thread ? 'Same conversation' : 'Same sender'} ↗
                  </a>
                </p>
              ))}
            </div>
          )}
        </section>
      )}
      <fieldset
        disabled={disabled || decision.isPending || !claim.available}
        onChange={(e) => e.stopPropagation()}
      >
        {!claim.dismissed && (
          <>
            {(choices.length > 0 || opportunities.length > 0) && (
              <>
                <select
                  aria-label="Destination application"
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                >
                  <option value="">Choose a destination</option>
                  {choices.map((i) => (
                    <option key={i.id} value={i.id}>
                      {i.company} · {i.role || 'Role unknown'} · {i.stage} · {i.id.slice(0, 6)}
                    </option>
                  ))}
                  {opportunities
                    .filter((o) => o.id !== claim.application_id)
                    .map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.company} · {o.role} · {o.opportunity}
                      </option>
                    ))}
                </select>
                <button
                  type="button"
                  disabled={!target}
                  onClick={() => decision.mutate(claim.application_id ? 'assign' : 'approve')}
                >
                  {claim.application_id ? 'Reassign' : 'Approve and assign'}
                </button>
                {mergeable && (
                  <button type="button" onClick={() => decision.mutate('merge')}>
                    Merge all evidence
                  </button>
                )}
              </>
            )}
            {(claim.application_id || target) && (
              <>
                <select
                  aria-label="Correct proposed stage"
                  value={edit ?? ''}
                  onChange={(e) => setEdit(e.target.value as Decision['corrected_stage'])}
                >
                  <option value="">Correct this event’s stage</option>
                  {stages.map((stage) => (
                    <option key={stage}>{stage}</option>
                  ))}
                </select>
                <button type="button" disabled={!edit} onClick={() => decision.mutate('edit')}>
                  Apply correction
                </button>
              </>
            )}
            {claim.application_id ? (
              <>
                <button type="button" onClick={() => decision.mutate('unlink')}>
                  Unlink
                </button>
                {siblings.length > 0 && claim.company && claim.role && (
                  <details>
                    <summary>Split into a separate record</summary>
                    {siblings.length > 1 &&
                      siblings.map((c) => (
                        <label key={c.id}>
                          <input
                            type="checkbox"
                            checked={selected.includes(c.id)}
                            onChange={(e) =>
                              setSelected(
                                e.target.checked
                                  ? [...selected, c.id]
                                  : selected.filter((id) => id !== c.id),
                              )
                            }
                          />
                          Include {c.stage} · {dateText(c.effective)}
                        </label>
                      ))}
                    <button
                      type="button"
                      disabled={selected.length === siblings.length}
                      onClick={() => decision.mutate('split')}
                    >
                      Preview split
                    </button>
                  </details>
                )}
              </>
            ) : (
              <>
                {claim.company && claim.role && (
                  <button type="button" onClick={() => decision.mutate('create')}>
                    Create separate record
                  </button>
                )}
                <button type="button" onClick={() => decision.mutate('reject')}>
                  Reject proposal
                </button>
                <button type="button" onClick={() => decision.mutate('dismiss')}>
                  Dismiss
                </button>
              </>
            )}
          </>
        )}
        {claim.can_undo && (
          <button type="button" onClick={() => decision.mutate('undo')}>
            Undo last change
          </button>
        )}
      </fieldset>
      {disabled && <small>Save your edits before moving evidence.</small>}
      {decision.isError && <p role="alert">{decision.error.message}</p>}
    </details>
  )
}
