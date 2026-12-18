import { useState, type FormEvent } from 'react'
import { LogOut } from 'lucide-react'
import { RouterProvider } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import './App.css'
import { router } from './app/router'
import { queryClient } from './app/queryClient'
import { apiGet } from './lib/api'
import type { components } from './lib/schema'

type Session = components['schemas']['Session']

export default function App() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const session = useQuery({
    queryKey: ['session'],
    queryFn: ({ signal }) => apiGet<Session>('/session/', signal),
    refetchOnWindowFocus: 'always',
    retry: false,
  })

  async function changeSession(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault()
    if (busy || !session.data) return
    const body = event ? Object.fromEntries(new FormData(event.currentTarget)) : undefined
    setBusy(true)
    setError('')
    try {
      const response = await fetch('/api/v1/session/', {
        method: event ? 'POST' : 'DELETE',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': session.data.csrfToken,
        },
        body: JSON.stringify(body),
      })
      if (!response.ok) {
        setError(response.status === 401 ? 'Check your username and password.' : 'Session update failed. Please try again.')
        await session.refetch()
        return
      }
      queryClient.clear()
      window.location.replace('/')
    } catch {
      setError('Could not reach Kairo. Check your connection.')
    } finally {
      setBusy(false)
    }
  }

  if (session.isError) return <main className="welcome">
    <p role="alert">Could not connect to Kairo.</p>
    <button onClick={() => void session.refetch()}>Retry</button>
  </main>
  if (!session.data) return <main className="welcome" role="status">Opening Kairo…</main>

  const user = session.data.user
  if (!user) return (
    <main className="welcome">
      <div className="welcome__brand"><img src="/favicon.svg" alt="" width="36" /> Kairo</div>
      <h1>Sign in</h1>
      <form className="card login" onSubmit={changeSession}>
        <label>Username<input name="username" required autoComplete="username" /></label>
        <label>Password<input name="password" required type="password" autoComplete="current-password" /></label>
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>Sign in</button>
      </form>
    </main>
  )
  return (
    <>
      <div className="account">
        <b aria-hidden="true">{user.username.slice(0,2).toUpperCase()}</b><span>{user.username}</span>
        {error && <span role="alert">{error}</span>}
        <button aria-label="Sign out" title="Sign out" disabled={busy} onClick={() => void changeSession()}><LogOut size={18}/></button>
      </div>
      <RouterProvider key={user.id} router={router} />
    </>
  )
}
