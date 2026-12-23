import { ChevronRight, Plus } from 'lucide-react'
import { dateText, group, type Item } from './data'

export function Heading({
  title,
  subtitle,
  add,
}: {
  title: string
  subtitle: string
  add?: () => void
}) {
  return (
    <header className="track-head">
      <div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {add && (
        <button className="primary" onClick={add}>
          <Plus size={18} />
          Add application
        </button>
      )}
    </header>
  )
}

export function Company({ item }: { item: Item }) {
  const initials = item.company
    .split(/[\s-]+/)
    .slice(0, 2)
    .map((w) => w[0])
    .join('')
    .toUpperCase()
  const index = [...item.company].reduce((v, c) => v + c.charCodeAt(0), 0) % 7
  return (
    <span className="company">
      <b aria-hidden="true" className={'mark mark-' + index}>
        {initials || '?'}
      </b>
      <span>
        <strong>{item.company || 'Employer unknown'}</strong>
        <small>{item.role || 'Role unknown'}</small>
      </span>
    </span>
  )
}

export function Badge({ item }: { item: Item }) {
  return <span className={'badge ' + group(item.stage)}>{item.stage}</span>
}

export function Rows({ rows, open }: { rows: Item[]; open: (i: Item) => void }) {
  return (
    <div className="tr-list">
      <div className="tr-row tr-caption">
        <span>Company & role</span>
        <span>Stage</span>
        <span>Applied on</span>
        <span>Updated</span>
      </div>
      {rows.map((i) => (
        <button key={i.id} className="tr-row" onClick={() => open(i)}>
          <Company item={i} />
          <Badge item={i} />
          <span>{dateText(i.applied)}</span>
          <span>{i.updated ? dateText(i.updated) : i.evidence ? 'Sample' : '—'}</span>
          <ChevronRight size={16} />
        </button>
      ))}
    </div>
  )
}
