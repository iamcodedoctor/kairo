import { useOutletContext } from 'react-router-dom'
import type { components } from '../../lib/schema'

export type Collection = components['schemas']['Collection']
export type Item = components['schemas']['Record']
export type Stage = Item['stage']
export type Context = {
  zone: string
  priorities: (Collection['priorities'][number] & { item: Item })[]
  opportunities: Collection['opportunities']
  claims: Collection['claims']
  items: Item[]
  stages: Stage[]
  demo: boolean
  csrf: string
  owner: string
  loading: boolean
  error: boolean
  personal: () => void
  refresh: () => void
}
export const useTracker = () => useOutletContext<Context>()
export const terminal: Stage[] = ['Hired', 'Rejected', 'Withdrawn', 'Closed']
export const stagesByGroup: Record<string, Stage[]> = {
  Submitted: ['Applied', 'Acknowledged'],
  Screening: ['Shortlisted', 'Assessment'],
  Interview: ['Interview', 'HR Discussion'],
  Offer: ['Negotiation', 'Offer Received'],
  Hired: ['Hired'],
  Closed: ['Rejected', 'Withdrawn', 'Closed'],
}
export function group(stage: Stage) {
  return Object.keys(stagesByGroup).find((g) => stagesByGroup[g].includes(stage)) ?? 'Review'
}
export const dateText = (date: string | null) =>
  date
    ? new Date(date.length === 10 ? date + 'T12:00:00' : date).toLocaleDateString(undefined, {
        day: 'numeric',
        month: 'short',
        year: 'numeric',
      })
    : '—'
export function recent(a: Item, b: Item) {
  return (
    (b.updated ?? b.applied ?? '').localeCompare(a.updated ?? a.applied ?? '') ||
    a.company.localeCompare(b.company)
  )
}
