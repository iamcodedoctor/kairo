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

  const signup = session.data?.signupEnabled && /^\/signup\/?$/.test(window.location.pathname)
  const registered = new URLSearchParams(window.location.search).has('registered')

  async function changeSession(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault()
    if (busy || !session.data) return
    const body = event ? Object.fromEntries(new FormData(event.currentTarget)) : undefined
    const registering = signup && !!event
    if (registering && body?.password1 !== body?.password2) {
      setError('Passwords do not match.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const response = await fetch(registering ? '/api/v1/signup/' : '/api/v1/session/', {
        method: event ? 'POST' : 'DELETE',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': session.data.csrfToken,
        },
        body: JSON.stringify(body),
      })
      if (!response.ok) {
        if (registering) {
          const { detail } = await response.json().catch(() => ({}))
          const message = typeof detail === 'string' ? detail : Object.values(detail ?? {}).flat()[0]
          setError(typeof message === 'string' ? message : 'Could not create your account. Please try again.')
        } else setError(response.status === 401 ? 'Check your username and password.' : 'Session update failed. Please try again.')
        await session.refetch()
        return
      }
      queryClient.clear()
      window.location.replace(registering ? '/?registered=1' : '/')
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
      <h1>{signup ? 'Sign up' : 'Sign in'}</h1>
      <form className="card login" onSubmit={changeSession}>
        {!signup && registered && <p role="status">Account created. Sign in to get started.</p>}
        <label>Username<input name="username" required maxLength={150} autoComplete="username" /></label>
        <label>Password<input name={signup ? 'password1' : 'password'} required type="password"
          minLength={signup ? 8 : undefined} maxLength={1024} autoComplete={signup ? 'new-password' : 'current-password'} /></label>
        {signup && <>
          <small>Use at least 8 characters.</small>
          <label>Confirm password<input name="password2" required type="password" maxLength={1024} autoComplete="new-password" /></label>
        </>}
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>{signup ? 'Create account' : 'Sign in'}</button>
        {session.data.signupEnabled && (signup
          ? <a href="/">Already have an account? Sign in</a>
          : <a href="/signup">Create account</a>)}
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
