import {
  ArrowUpRight,
  BriefcaseBusiness,
  Check,
  CirclePause,
  Inbox,
  MailOpen,
  ScanText,
  Sparkles,
  type LucideIcon,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTracker } from '../features/tracker/data'
import type { components } from '../lib/schema'
import './InboxProgress.css'

type Mailbox = components['schemas']['Status']
const num = (n: number) => n.toLocaleString()

function Stage({
  icon: Icon,
  name,
  count,
  total,
  note,
  busy,
  paused,
}: {
  icon: LucideIcon
  name: string
  count: number
  total?: number
  note: string
  busy: boolean
  paused?: boolean
}) {
  const done = !paused && !busy && count > 0 && (total === undefined || count === total)
  return (
    <div className={'inbox-stage' + (busy ? ' is-busy' : '')}>
      <div>
        <Icon size={18} />
        {name}
        {paused ? <CirclePause size={16} /> : done ? <Check size={16} /> : busy && <i />}
      </div>
      <strong>
        {num(count)}
        {total !== undefined && <small> / {num(total)}</small>}
      </strong>
      <progress
        aria-label={name}
        max={total || count || 1}
        value={busy && total === undefined ? undefined : count}
      />
      <span>{note}</span>
    </div>
  )
}

export default function InboxProgress({ box }: { box: Mailbox }) {
  const { personal } = useTracker()
  const total = Object.values(box.counts).reduce((a, b) => a + b, 0)
  const remaining = box.counts.pending ?? 0
  const eligible = box.counts.ready ?? 0
  const analyzed = Object.values(box.shadow_counts).reduce((a, b) => a + b, 0)
  const active = box.state === 'active'
  const aiPaused = !active || box.automation_paused
  const auto = box.tracking || (!box.auto_workers && box.shadow_enabled)
  const discovering = active && (box.discovering || box.stage === 'list' || box.stage === 'history')
  const analyzing = !aiPaused && box.analyzing > 0
  const waiting = Math.max(0, eligible - analyzed)
  const percent = eligible ? Math.floor((100 * analyzed) / eligible) : 0
  const headline = !active
    ? box.state === 'paused'
      ? 'Inbox sync paused'
      : 'Reconnect Gmail'
    : discovering
      ? 'Scanning your inbox'
      : remaining
        ? 'Reading your messages'
        : aiPaused
          ? 'Analysis paused'
          : analyzing
            ? 'Finding job updates'
            : box.failures
              ? 'Some messages need attention'
              : box.sync_activity !== 'idle' || box.stage === 'queued'
                ? 'Checking for mail'
                : !auto
                  ? 'Inbox synced'
                  : waiting
                    ? 'Waiting for analysis'
                    : 'You’re up to date'
  const aiNote = aiPaused
    ? 'Paused'
    : analyzing
      ? 'Analyzing now'
      : !box.shadow_enabled
        ? 'Unavailable'
        : !auto
          ? 'Tracking off'
          : waiting
            ? num(waiting) + ' remaining'
            : eligible
              ? 'Analysis complete'
              : 'Waiting for mail'
  return (
    <>
      <div className="inbox-hero">
        <div>
          <span className="inbox-kicker">
            <Inbox size={16} /> Gmail ·{' '}
            {active ? 'Connected' : box.state === 'paused' ? 'Paused' : 'Offline'}
          </span>
          <h3 role="status">{headline}</h3>
          <p>
            {num(total)} messages found since{' '}
            {new Date(box.start).toLocaleDateString(undefined, {
              month: 'short',
              day: 'numeric',
              year: 'numeric',
            })}
          </p>
        </div>
        <div className="inbox-ring" aria-label="AI analysis of eligible emails">
          <svg viewBox="0 0 100 100" aria-hidden="true">
            <circle cx="50" cy="50" r="45" />
            <circle cx="50" cy="50" r="45" pathLength="100" strokeDasharray={percent + ' 100'} />
          </svg>
          <strong>{eligible ? percent + '%' : '—'}</strong>
          <span>Analyzed</span>
        </div>
      </div>
      <div className="inbox-stages">
        <Stage
          icon={Inbox}
          name="Found"
          count={total}
          busy={discovering}
          paused={!active}
          note={
            !active
              ? 'Sync stopped'
              : discovering
                ? 'Scanning Gmail'
                : box.last_success
                  ? 'Last sync ' +
                    new Date(box.last_success).toLocaleTimeString([], {
                      hour: '2-digit',
                      minute: '2-digit',
                    })
                  : 'Waiting for sync'
          }
        />
        <Stage
          icon={MailOpen}
          name="Checked"
          count={total - remaining}
          total={total}
          busy={active && box.parsing > 0}
          paused={!active}
          note={remaining ? num(remaining) + ' left to read' : num(eligible) + ' ready for AI'}
        />
        <Stage
          icon={Sparkles}
          name="AI analysis"
          count={analyzed}
          total={eligible}
          busy={analyzing}
          paused={aiPaused}
          note={aiNote}
        />
      </div>
      <div className="inbox-results">
        <Link to="/applications" onClick={personal}>
          <BriefcaseBusiness />
          <span>
            <strong>{num(box.applications)} applications</strong>
            {num(box.linking)} emails linked
          </span>
          <ArrowUpRight />
        </Link>
        <Link to="/review" onClick={personal}>
          <ScanText />
          <span>
            <strong>{num(box.review)} to review</strong>Check uncertain matches
          </span>
          <ArrowUpRight />
        </Link>
      </div>
    </>
  )
}
