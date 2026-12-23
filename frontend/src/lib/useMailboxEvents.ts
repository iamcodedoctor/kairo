import { useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'

// Collapse bursts of commits into one refresh without postponing it indefinitely.
export function useMailboxEvents(owner: string, enabled: boolean) {
  const cache = useQueryClient()
  useEffect(() => {
    if (!enabled || !window.EventSource) return
    const events = new EventSource('/api/v1/mailbox/events/')
    let timer: number | undefined
    let results = false
    events.onmessage = (event) => {
      results ||= event.data !== 'progress'
      if (timer !== undefined) return
      timer = window.setTimeout(() => {
        const keys = results
          ? ['mailbox', 'shadow-inbox', 'applications', 'commitments']
          : ['mailbox', 'shadow-inbox']
        results = false
        timer = undefined
        for (const key of keys) {
          void cache.invalidateQueries({ queryKey: [key, owner] }, { cancelRefetch: false })
        }
      }, 250)
    }
    return () => {
      events.close()
      window.clearTimeout(timer)
    }
  }, [cache, owner, enabled])
}
