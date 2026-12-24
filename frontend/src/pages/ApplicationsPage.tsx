import Commitments from '../features/tracker/Commitments'
import { MailActivity } from '../features/tracker/MailActivity'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Columns3, List, Search, SlidersHorizontal } from 'lucide-react'
import {
  group,
  recent,
  stagesByGroup,
  terminal,
  useTracker,
  type Item,
  type Stage,
} from '../features/tracker/data'
import { Badge, Company, Heading, Rows } from '../features/tracker/Shared'
import Detail from '../features/tracker/Detail'

const pageSize = 15
export default function ApplicationsPage({
  mode = 'list',
}: {
  mode?: 'list' | 'review' | 'archive'
}) {
  const { items, priorities, claims, opportunities, demo, loading, error, refresh, stages } =
    useTracker()
  const [params, setParams] = useSearchParams()
  const [selected, select] = useState<Item | null | undefined>()
  const linked=items.find(item=>item.id===params.get('card'))
  const detail=selected===undefined?linked:selected
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState('updated')
  const [page, setPage] = useState(0)
  const stage = params.get('stage') ?? ''
  const board = params.get('view') === 'board' && mode === 'list'
  function param(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
    setPage(0)
  }
  if (error) return <button onClick={refresh}>Could not load applications. Retry</button>
  if (loading) return <p role="status">Loading applications…</p>
  const issues =
    mode === 'review'
      ? priorities.filter(
          (p) =>
            p.issue &&
            [p.item.company, p.item.role, p.title, p.issue]
              .join(' ')
              .toLowerCase()
              .includes(search.trim().toLowerCase()),
        )
      : []
  const pending =
    mode === 'review'
      ? claims.filter(
          (c) =>
            !c.application_id &&
            [c.company, c.recruiter, c.role, c.body, c.stage, c.reason, c.identifier]
              .join(' ')
              .toLowerCase()
              .includes(search.trim().toLowerCase()),
        )
      : []
  const groups = new Map<string, typeof pending>()
  for (const c of pending) {
    const key = JSON.stringify([c.thread || c.message, c.reason, c.identifier, c.dismissed])
    const group = groups.get(key) ?? []
    group.push(c)
    groups.set(key, group)
  }
  const leads =
    mode === 'list' && !stage && !board
      ? opportunities.filter((o) =>
          [o.company, o.role, o.opportunity]
            .join(' ')
            .toLowerCase()
            .includes(search.trim().toLowerCase()),
        )
      : []
  const pool = items.filter((i) =>
    mode === 'archive'
      ? i.archived
      : !i.archived && (mode === 'review' ? i.stage === 'Review' : i.stage !== 'Review'),
  )
  const filtered = pool
    .filter((i) => {
      const stageOk =
        !stage ||
        stage === i.stage ||
        (stage === 'active' && !terminal.includes(i.stage)) ||
        stage === 'group-' + group(i.stage)
      return (
        stageOk &&
        [i.company, i.role, i.notes, i.evidence?.subject]
          .join(' ')
          .toLowerCase()
          .includes(search.trim().toLowerCase())
      )
    })
    .sort((a, b) =>
      sort === 'company'
        ? a.company.localeCompare(b.company)
        : sort === 'applied'
          ? (b.applied ?? '').localeCompare(a.applied ?? '') || recent(a, b)
          : recent(a, b),
    )
  const last = Math.max(0, Math.ceil(filtered.length / pageSize) - 1),
    current = Math.min(last, page)
  const head = mode === 'review' ? 'Needs attention' : mode === 'archive' ? 'Archive' : 'Applications'
  const subtitle =
    mode === 'review'
      ? 'Search by sender, company or role. Expand a message to check its evidence or link it to an application.'
      : mode === 'archive'
        ? 'Archived items stay here until you restore them.'
        : demo
          ? 'Synthetic applications and email previews.'
          : 'Track roles, update stages and keep your notes together.'
  return (
    <section className="tracker">
      <Heading
        title={head}
        subtitle={subtitle}
        add={mode === 'list' ? () => select(null) : undefined}
      />
      {mode === "list" && import.meta.env.VITE_EVALUATION === "1" && <Link to="/evaluation/history">Synthetic email histories →</Link>}
      {mode!=="archive"&&import.meta.env.VITE_FOLLOWUPS==="1"&&<Link className="mail-bridge" to={mode==="review"?"/mailbox-test/history#review":"/mailbox-test/history"}><strong>{mode==="review"?"Review unassigned Gmail messages":"Open live Gmail histories"} →</strong><span>Test workspace · Separate from your personal applications</span></Link>}
      {mode==="list"&&import.meta.env.VITE_SHADOW==="1"&&<Link className="mail-bridge" to="/gmail-preview"><strong>Gmail tracking →</strong><span>Manage automatic creation and email updates</span></Link>}
      <div className="filters">
        <label>
          <Search size={17} />
          <input
            type="search"
            aria-label="Search applications"
            placeholder="Search company, role or notes"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(0)
            }}
          />
        </label>
        {mode !== 'review' && (
          <label>
            <SlidersHorizontal size={16} />
            <select
              aria-label="Filter by stage"
              value={stage}
              onChange={(e) => param('stage', e.target.value)}
            >
              <option value="">All stages</option>
              <option value="active">Active only</option>
              {stage.startsWith('group-') && <option value={stage}>{stage.slice(6)} group</option>}
              {stages.map((s) => (
                <option key={s}>{s}</option>
              ))}
              {mode === 'archive' && <option>Review</option>}
            </select>
          </label>
        )}
        <label>
          <select
            aria-label="Sort applications"
            value={sort}
            onChange={(e) => {
              setSort(e.target.value)
              setPage(0)
            }}
          >
            <option value="updated">Last updated</option>
            <option value="company">Company A–Z</option>
            <option value="applied">Applied date</option>
          </select>
        </label>
        {mode === 'list' && (
          <div className="view-switch">
            <button aria-label="List view" aria-pressed={!board} onClick={() => param('view', '')}>
              <List size={18} />
            </button>
            <button
              aria-label="Board view"
              aria-pressed={board}
              onClick={() => param('view', 'board')}
            >
              <Columns3 size={18} />
            </button>
          </div>
        )}
      </div>
      {issues.length > 0 && (
        <section className="panel">
          <header>
            <h2>Commitments to check</h2>
          </header>
          {issues.map((p, index) => (
            <button className="review-row" key={index} onClick={() => select(p.item)}>
              <span>
                {p.item.company} · {p.title}
                <small>{p.issue}</small>
              </span>
              <ChevronRight size={17} />
            </button>
          ))}
        </section>
      )}
      {leads.length > 0 && (
        <section className="panel lead-list">
          <h2>Recruiter opportunities · {leads.length}</h2>
          <p>These conversations are separate from application totals.</p>
          {leads.map((o) => (
            <details key={o.id}>
              <summary>
                {o.company || 'Employer unknown'} · {o.role || 'Role unknown'} · {o.opportunity}
              </summary>
              <Commitments key={o.version} id={o.id} disabled={false} close={refresh} />
              {claims
                .filter((c) => c.application_id === o.id)
                .map((c) => (
                  <MailActivity key={c.id + c.version} claim={c} />
                ))}
            </details>
          ))}
        </section>
      )}
      {[...groups].map(([key, group]) => (
        <section key={key}>
          {group.length > 1 && (
            <h3>
              {group.length} related messages · {group[0].reason}
            </h3>
          )}
          {group.map((c) => (
            <MailActivity key={c.id + c.version} claim={c} />
          ))}
        </section>
      ))}
      {!filtered.length &&
      (pending.length || leads.length || issues.length) ? null : !filtered.length ? (
        <div className="panel blank">
          <h2>
            {pool.length
              ? 'No matches'
              : mode === 'review'
                ? 'All caught up'
                : mode === 'archive'
                  ? 'Your archive is empty'
                  : 'No applications yet'}
          </h2>
          {pool.length ? (
            <button
              onClick={() => {
                setSearch('')
                param('stage', '')
              }}
            >
              Clear filters
            </button>
          ) : (
            <Link to="/">Back to overview</Link>
          )}
        </div>
      ) : board ? (
        <div className="board">
          {Object.entries(stagesByGroup).map(([title, choices]) => {
            const column = filtered.filter((i) => choices.includes(i.stage as Stage))
            if (!column.length) return null
            return (
              <section key={title}>
                <h3>
                  {title} <small>{column.length}</small>
                </h3>
                {column.map((i) => (
                  <button key={i.id} onClick={() => select(i)}>
                    <Company item={i} />
                    <Badge item={i} />
                  </button>
                ))}
              </section>
            )
          })}
        </div>
      ) : (
        <section className="panel">
          <Rows rows={filtered.slice(current * pageSize, (current + 1) * pageSize)} open={select} />
          <footer className="pager">
            <span>
              {current * pageSize + 1}–{Math.min(filtered.length, (current + 1) * pageSize)} of{' '}
              {filtered.length}
            </span>
            <button
              disabled={!current}
              aria-label="Previous page"
              onClick={() => setPage(current - 1)}
            >
              <ChevronLeft size={17} />
            </button>
            {current + 1} / {last + 1}
            <button
              disabled={current === last}
              aria-label="Next page"
              onClick={() => setPage(current + 1)}
            >
              <ChevronRight size={17} />
            </button>
          </footer>
        </section>
      )}
      {detail !== undefined && <Detail item={detail} close={() => {select(undefined);if(params.has("card"))param("card","")}} />}
    </section>
  )
}
