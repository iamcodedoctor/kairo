import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowUpRight,
  ArrowRight,
  BriefcaseBusiness,
  CalendarCheck2,
  ChevronRight,
  Inbox,
  FileCheck2,
  Activity,
} from 'lucide-react'
import { useTracker, recent, terminal, stagesByGroup, type Item } from '../features/tracker/data'
import { MailActivity } from '../features/tracker/MailActivity'
import Detail from '../features/tracker/Detail'
import { Company, Heading, Rows } from '../features/tracker/Shared'

const colors = ['#146653', '#ceb566', '#75b6ac', '#9a97d7', '#8ca94f', '#d7dfdd']
export default function DashboardPage() {
  const { items, zone, priorities, claims, opportunities, demo, error, loading, refresh } =
    useTracker()
  const [selected, select] = useState<Item | null | undefined>()
  const [sender, setSender] = useState('')
  if (error) return <button onClick={refresh}>Could not load your dashboard. Retry</button>
  if (loading) return <p role="status">Loading dashboard…</p>
  const apps = items.filter((i) => !i.archived && i.stage !== 'Review').sort(recent)
  const review = items.filter((i) => !i.archived && i.stage === 'Review').sort(recent)
  const issues = priorities.filter((p) => p.issue)
  const upcoming = priorities
    .filter((p) => !p.issue)
    .sort((a, b) => (a.instant ?? 'z').localeCompare(b.instant ?? 'z'))
  const pending = claims.filter((c) => !c.application_id && !c.dismissed)
  const query = sender.trim().toLowerCase()
  const matches = pending.filter((c) =>
    [c.company, c.recruiter, c.role].join(' ').toLowerCase().includes(query),
  )
  const stats = [
    { label: 'Applications', icon: BriefcaseBusiness, stage: '', value: apps.length },
    {
      label: 'Active',
      icon: Activity,
      stage: 'active',
      value: apps.filter((i) => !terminal.includes(i.stage)).length,
    },
    {
      label: 'Interviews',
      icon: CalendarCheck2,
      stage: 'Interview',
      value: apps.filter((i) => i.stage === 'Interview').length,
    },
    {
      label: 'Offers',
      icon: FileCheck2,
      stage: 'Offer Received',
      value: apps.filter((i) => i.stage === 'Offer Received').length,
    },
  ]
  const segments = Object.entries(stagesByGroup).map(([title, stages], index) => ({
    title,
    color: colors[index],
    value: apps.filter((i) => stages.includes(i.stage)).length,
  }))
  const ring = segments
    .map((s, index) => {
      const start =
        (segments.slice(0, index).reduce((sum, entry) => sum + entry.value, 0) / apps.length) * 100
      const end = start + (s.value / apps.length) * 100
      return s.value ? `${s.color} ${start}% ${end - 0.22}%, white ${end - 0.22}% ${end}%` : ''
    })
    .filter(Boolean)
  return (
    <section className="tracker">
      <Heading
        title="Job search overview"
        subtitle={
          demo
            ? 'Synthetic applications, opportunities and email previews.'
            : 'Your applications and next steps at a glance.'
        }
        add={() => select(null)}
      />
      <div className="stats">
        {stats.map(({ label, stage, icon: Icon, value }) => (
          <Link
            key={label}
            to={stage ? '/applications?stage=' + encodeURIComponent(stage) : '/applications'}
          >
            <span>
              <Icon size={20} />
            </span>
            <div>
              {label}
              <strong>{value}</strong>
            </div>
            <ArrowUpRight size={16} />
          </Link>
        ))}
      </div>
      <div className="overview-panels">
        <section className="panel">
          <header>
            <h2>Application stages</h2>
            <Link to="/applications?view=board">
              Board <ArrowRight size={15} />
            </Link>
          </header>
          <div className="chart">
            <div
              className="ring"
              aria-hidden="true"
              style={{
                background: ring.length ? 'conic-gradient(' + ring.join(',') + ')' : '#e7eeea',
              }}
            >
              <div>
                <strong>{apps.length}</strong>Total
              </div>
            </div>
            <div className="legend">
              {segments.map((s) => (
                <Link key={s.title} to={'/applications?stage=group-' + s.title}>
                  <i style={{ background: s.color }} />
                  {s.title}
                  <b>{s.value}</b>
                </Link>
              ))}
            </div>
          </div>
        </section>
        <section className="panel attention-panel">
          <header>
            <h2>
              Needs attention <small>{review.length + pending.length + issues.length}</small>
            </h2>
            <Link to="/review">
              View all <ArrowRight size={15} />
            </Link>
          </header>
          {pending.length > 0 && (
            <input
              className="attention-search"
              type="search"
              aria-label="Search pending emails by sender, company or role"
              placeholder="Search by sender, company or role"
              value={sender}
              onChange={(e) => setSender(e.target.value)}
            />
          )}
          {query && pending.length > 0 && !matches.length && <p>No matching pending emails.</p>}
          {!query && issues.slice(0, 3).map((p, i) => (
            <button key={i} className="review-row" onClick={() => select(p.item)}>
              <span>
                {p.title} · {p.issue}
              </span>
              <ChevronRight size={17} />
            </button>
          ))}
          {matches.slice(0, query ? 5 : Math.max(0, 3 - issues.length)).map((c) => (
            <MailActivity key={c.id + c.version} claim={c} close={() => setSender('')} />
          ))}
          {review.length || pending.length || issues.length ? (
            !query &&
            review.slice(0, Math.max(0, 3 - pending.length - issues.length)).map((item) => (
              <button key={item.id} className="review-row" onClick={() => select(item)}>
                <Company item={item} />
                <ChevronRight size={17} />
              </button>
            ))
          ) : (
            <div className="blank">
              <Inbox size={32} />
              <strong>All caught up</strong>
              <p>No messages need review.</p>
            </div>
          )}
        </section>
      </div>
      {upcoming.length > 0 && (
        <section className="panel">
          <header>
            <h2>Appointments and tasks</h2>
          </header>
          {upcoming.slice(0, 5).map((p, i) => (
            <button key={i} className="review-row" onClick={() => select(p.item)}>
              <span>
                {p.item.company} · {p.title}
                <small>
                  {p.status}
                  {p.instant
                    ? ' · ' +
                      new Date(p.instant).toLocaleString(undefined, { timeZone: zone }) +
                      ' ' +
                      zone
                    : ''}
                </small>
              </span>
              <ChevronRight size={17} />
            </button>
          ))}
        </section>
      )}
      {opportunities.length > 0 && (
        <Link className="review-row" to="/applications">
          Recruiter opportunities · {opportunities.length} <ChevronRight size={17} />
        </Link>
      )}
      <section className="panel">
        <header>
          <h2>{apps.some((i) => i.updated) ? 'Recently updated' : 'Applications'}</h2>
          <Link to="/applications">
            View all <ArrowRight size={15} />
          </Link>
        </header>
        {apps.length ? (
          <Rows rows={apps.slice(0, 6)} open={select} />
        ) : (
          <div className="blank">Add an application to start tracking your search.</div>
        )}
      </section>
      {selected !== undefined && <Detail item={selected} close={() => select(undefined)} />}
    </section>
  )
}
