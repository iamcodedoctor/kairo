import { NavLink, Outlet } from 'react-router-dom'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  LayoutDashboard,
  BriefcaseBusiness,
  Archive,
  Inbox,
  Settings,
  FlaskConical,
  Mail,
  ChevronDown,
  CalendarDays,
  Layers3,
} from 'lucide-react'
import type { Collection, Context, Stage } from '../features/tracker/data'
import type { components } from '../lib/schema'
import { apiGet } from '../lib/api'
import './AppLayout.css'
import '../features/tracker/tracker.css'

const nav = [
  { label: 'Overview', path: '/', icon: LayoutDashboard },
  { label: 'Applications', path: '/applications', icon: BriefcaseBusiness },
  { label: 'Review', path: '/review', icon: Inbox },
  { label: 'Archive', path: '/archive', icon: Archive },
]
const tools = [
  ...(import.meta.env.VITE_EVALUATION === '1'
    ? [{ label: 'AI evaluation', path: '/evaluation', icon: FlaskConical }]
    : []),
  ...(import.meta.env.VITE_MAIL_TEST === '1'
    ? [{ label: 'Mailbox test', path: '/mailbox-test', icon: Mail }]
    : []),
  { label: 'Settings', path: '/settings', icon: Settings },
]
export default function AppLayout() {
  const session = useQueryClient().getQueryData<components['schemas']['Session']>(['session'])!
  const owner = session.user!.id
  const key = 'kairo:workspace:' + owner
  const [workspace, setWorkspace] = useState(() => sessionStorage.getItem(key) ?? '')
  const query = useQuery({
    queryKey: ['applications', owner],
    queryFn: ({ signal }) => apiGet<Collection>('/applications/', signal),
  })
  const demo = !!query.data?.demo_available && workspace !== 'personal'
  const items = query.data?.records.filter((i) => i.demo === demo) ?? []
  const count = items.filter((i) => !i.archived && i.stage === 'Review').length
  const context: Context = {
    items,
    stages: (query.data?.stages ?? []) as Stage[],
    owner,
    demo,
    csrf: session.csrfToken,
    loading: query.isPending,
    error: query.isError,
    refresh: () => void query.refetch(),
  }
  return (
    <div className="app-layout">
      <header className="app-brand">
        <img src="/favicon.svg" alt="" width="36" height="36" />
        Kairo
      </header>
      <nav className="app-nav" aria-label="Main navigation">
        {[nav, tools].map((section, index) => (
          <div key={index}>
            <span className="nav-heading">{index ? 'Workspace' : 'Job search'}</span>
            {section.map(({ label, path, icon: Icon }) => (
              <NavLink
                key={path}
                to={path}
                end={path === '/'}
                className={({ isActive }) => 'nav-link' + (isActive ? ' nav-link--active' : '')}
              >
                <Icon size={18} />
                {label}
                {path === '/review' && count > 0 && <small>{count}</small>}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <main className="app-content">
        <div className="workspace-bar">
          <div className="space-select">
            <Layers3 size={17} />
            {query.data?.demo_available ? (
              <>
                <select
                  aria-label="Workspace"
                  value={demo ? 'demo' : 'personal'}
                  onChange={(e) => {
                    setWorkspace(e.target.value)
                    sessionStorage.setItem(key, e.target.value)
                  }}
                >
                  <option value="demo">Demo workspace</option>
                  <option value="personal">My applications</option>
                </select>
                <ChevronDown size={14} />
              </>
            ) : (
              'My workspace'
            )}
          </div>
          <span>
            <CalendarDays size={15} />
            {new Date().toLocaleDateString(undefined, {
              weekday: 'short',
              month: 'short',
              day: 'numeric',
              year: 'numeric',
            })}
          </span>
        </div>
        <Outlet key={String(demo)} context={context} />
      </main>
    </div>
  )
}
