import { Link } from 'react-router-dom'
import MailboxPanel from './MailboxPanel'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiGet } from '../lib/api'
import type { components } from '../lib/schema'

type Preferences = components['schemas']['Preference']
type Session = components['schemas']['Session']

export default function SettingsPage() {
  const cache = useQueryClient()
  const session = cache.getQueryData<Session>(['session'])
  const queryKey = ['settings', session?.user?.id]
  const settings = useQuery({
    queryKey,
    queryFn: ({ signal }) => apiGet<Preferences>('/settings/', signal),
  })
  const save = useMutation({
    mutationFn: async (time_zone: string) => {
      const response = await fetch('/api/v1/settings/', {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': session?.csrfToken ?? '',
        },
        body: JSON.stringify({ time_zone }),
      })
      if (!response.ok) throw new Error('Save failed')
      return response.json() as Promise<Preferences>
    },
    onSuccess: (prefs) => {
      cache.setQueryData(queryKey, prefs)
      void cache.invalidateQueries({ queryKey: ['applications', session?.user?.id] })
      void cache.invalidateQueries({ queryKey: ['commitments', session?.user?.id] })
    },
  })
  return (
    <section className="page inbox-settings">
      <h1>Settings</h1>
      {session?.user && (
        <MailboxPanel
          automatic={!!session.autoWorkers}
          owner={session.user.id}
          csrf={session.csrfToken}
        />
      )}
      {import.meta.env.VITE_EVALUATION === '1' && <Link to="/evaluation">AI evaluation →</Link>}
      {import.meta.env.VITE_MAIL_TEST === '1' && <Link to="/mailbox-test">Mailbox test →</Link>}
      {settings.isPending && <p>Loading preferences…</p>}
      {settings.isError && <p role="alert">Could not load preferences.</p>}
      {settings.data && (
        <form
          className="card zone-settings"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate(String(new FormData(event.currentTarget).get('zone')))
          }}
        >
          <label htmlFor="zone">Display time zone</label>
          <select
            id="zone"
            name="zone"
            defaultValue={settings.data.time_zone}
            onChange={() => save.reset()}
          >
            {[...new Set(['UTC', settings.data.time_zone, ...Intl.supportedValuesOf('timeZone')])].map(
              (zone) => (
                <option key={zone}>{zone}</option>
              ),
            )}
          </select>
          <button disabled={save.isPending}>Save preferences</button>
          {save.isSuccess && <p role="status">Saved.</p>}
          {save.isError && <p role="alert">Could not save preferences.</p>}
        </form>
      )}
    </section>
  )
}
