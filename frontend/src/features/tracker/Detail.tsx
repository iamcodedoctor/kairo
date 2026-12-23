import Commitments from './Commitments'
import { MailActivity } from './MailActivity'
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Archive, ArchiveRestore, Check, History, Mail, X } from 'lucide-react'
import { dateText, useTracker, type Item, type Stage, type Collection } from './data'

export default function Detail({ item, close }: { item: Item | null; close: () => void }) {
  const { owner, csrf, demo, stages, claims } = useTracker()
  const dialog = useRef<HTMLDialogElement>(null)
  const form = useRef<HTMLFormElement>(null)
  const cache = useQueryClient()
  const [openedVersion] = useState(item?.version)
  const [dirty, setDirty] = useState(false)
  const [stage, setStage] = useState<Stage>(item?.stage ?? 'Applied')
  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => el.close()
  }, [])
  const save = useMutation({
    mutationFn: async (archive: boolean) => {
      const values = Object.fromEntries(new FormData(form.current!))
      const payload = {
        ...values,
        stage,
        applied: values.applied || null,
        archived: archive,
        ...(item ? { version: openedVersion } : { demo }),
      }
      const response = await fetch('/api/v1/applications/' + (item ? item.id + '/' : ''), {
        method: item ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify(payload),
      })
      if (response.status === 409) {
        void cache.invalidateQueries({ queryKey: ['applications', owner] })
        throw new Error('Another edit was saved. Copy your changes and reopen this record.')
      }
      if (!response.ok) throw new Error('Could not save. Check the fields and your connection.')
      return response.json() as Promise<Item>
    },
    onSuccess: (saved) => {
      cache.setQueryData<Collection>(
        ['applications', owner],
        (old) =>
          old && { ...old, records: [saved, ...old.records.filter((r) => r.id !== saved.id)] },
      )
      void cache.invalidateQueries({ queryKey: ['applications', owner] })
      close()
    },
  })
  function dismiss() {
    if (!save.isPending && (!dirty || window.confirm('Discard unsaved changes?'))) close()
  }
  return (
    <dialog
      className="detail"
      aria-labelledby="detail-title"
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault()
        dismiss()
      }}
      onClick={(e) => {
        if (e.target === dialog.current) dismiss()
      }}
    >
      <form
        ref={form}
        onChange={() => setDirty(true)}
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(item?.archived ?? false)
        }}
      >
        <header>
          <div>
            <small>{demo ? 'Demo workspace' : 'My applications'}</small>
            <h2 id="detail-title">
              {item
                ? item.stage === 'Review'
                  ? 'Review message'
                  : 'Application details'
                : 'Add application'}
            </h2>
          </div>
          <button type="button" aria-label="Close panel" onClick={dismiss}>
            <X size={21} />
          </button>
        </header>
        <div className="detail-content">
          {item?.evidence && (
            <details className="source" open={item.stage === 'Review'}>
              <summary>
                <Mail size={16} /> Synthetic email
              </summary>
              <h3>{item.evidence.subject}</h3>
              <p>{item.evidence.body}</p>
              <small>Provisional label · {item.evidence.expected.replaceAll('_', ' ')}</small>
            </details>
          )}
          {item?.stage === 'Review' && (
            <p>
              Check the company and role before assigning a stage. Archive messages that don’t
              belong in the tracker.
            </p>
          )}
          <small>Enter a company, a role, or both. Leave unknown details blank.</small>
          <label>
            Company or employer
            <input
              pattern=".*\S.*"
              maxLength={160}
              name="company"
              defaultValue={item?.company}
              placeholder="Company name"
            />
          </label>
          <label>
            Role (optional)
            <input
              pattern=".*\S.*"
              maxLength={160}
              name="role"
              defaultValue={item?.role}
              placeholder="Job title"
            />
          </label>
          <div className="paired">
            <label>
              Stage
              <select
                aria-label="Stage"
                value={stage}
                onChange={(e) => setStage(e.target.value as Stage)}
              >
                {[...stages, 'Review'].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label>
              Applied on
              <input type="date" name="applied" defaultValue={item?.applied ?? ''} />
            </label>
          </div>
          <label>
            Notes
            <textarea
              name="notes"
              maxLength={5000}
              rows={4}
              placeholder="Contacts, next steps, or details to remember…"
              defaultValue={item?.notes}
            />
          </label>
          {item && item.version > 0 && (
            <Commitments
              id={item.id}
              close={close}
              disabled={dirty || save.isPending || item.archived}
            />
          )}
          {item && (
            <section className="activity">
              <h3>
                <History size={18} />
                Timeline
              </h3>
              {claims
                .filter((c) => c.application_id === item.id)
                .map((c) => (
                  <MailActivity
                    key={c.id}
                    claim={c}
                    disabled={dirty || save.isPending}
                    close={close}
                  />
                ))}
              {item.history
                .slice()
                .reverse()
                .map((entry, index) => (
                  <div key={index}>
                    {entry.text}
                    <small>{dateText(entry.at)}</small>
                  </div>
                ))}
              {item.evidence && (
                <div>
                  Synthetic source<small>{item.evidence.subject}</small>
                </div>
              )}
            </section>
          )}
          {save.isError && <p role="alert">{save.error.message}</p>}
        </div>
        <footer>
          {item ? (
            <button
              disabled={save.isPending}
              type="button"
              onClick={() => {
                if (form.current?.reportValidity()) save.mutate(!item.archived)
              }}
            >
              {item.archived ? <ArchiveRestore size={16} /> : <Archive size={16} />}
              {item.archived ? 'Restore' : 'Archive'}
            </button>
          ) : (
            <button type="button" onClick={dismiss}>
              Cancel
            </button>
          )}
          <button disabled={save.isPending} className="primary">
            <Check size={16} />
            {save.isPending ? 'Saving…' : item ? 'Save changes' : 'Add application'}
          </button>
        </footer>
      </form>
    </dialog>
  )
}
