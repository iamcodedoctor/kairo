import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import type { components } from '../lib/schema'

import FollowupRun, {type Run} from './FollowupRun'
type Batch = {
  live?:Run
  recipient: string
  sender: string
  connected: boolean
  total: number
  batchId: string | null
  sizes: number[]
  archived: number
  generated: number
  acknowledged: number
  sent: number
  status: string
  marker: string
}

const endpoint = '/api/v1/mailbox/test/'
const labels: Record<string, string> = {
  running: 'Generating the next email…',
  sending: 'Sending through Gmail…',
  generation_failed: 'Generation stopped. Check Ollama on Senyu, then resume.',
  reauthorize: 'Sign in again with the same sender to continue.',
  paused: 'Paused',
  uncertain: 'Delivery needs verification',
  complete: 'Batch complete',
}

export default function MailboxTestPage() {
  const [size, setSize] = useState(100)
  const cache = useQueryClient()
  const session = cache.getQueryData<components['schemas']['Session']>(['session'])
  const batch = useQuery({
    queryKey: ['mailbox-test', session?.user?.id],
    queryFn: async ({ signal }): Promise<Batch> => {
      const response = await fetch(endpoint, { signal })
      if (!response.ok) throw new Error('Sender unavailable')
      return response.json()
    },
    refetchInterval: 3000,
    retry: false,
  })
  const data = batch.data
  const control = useMutation({
    mutationFn: async ({ action, sender }: { action: string, sender?: string }) => {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': session?.csrfToken ?? '' },
        body: JSON.stringify({ action, sender, marker: data?.marker, batchId: data?.batchId, size:data?.live?data.total:size }),
      })
      if (response.status === 400) throw new Error('Use a different Gmail address from the recipient.')
      if (!response.ok) throw new Error('Check the Gmail connection and refresh this page.')
      if (action === 'authorize') {
        window.location.assign((await response.json()).url)
      } else {
        await batch.refetch()
      }
    },
  })
  const button = (action: string, label: string) => (
    <button disabled={control.isPending} onClick={() => control.mutate({ action })}>{label}</button>
  )
  const resume = data?.status === 'reauthorize'
  const failed = new URLSearchParams(window.location.search).get('auth') === 'failed'
  if(data?.live)return <FollowupRun run={data.live} {...data} failed={failed||control.isError||batch.isError} busy={control.isPending} act={action=>control.mutate({action,sender:data.sender})}/>
  return <section className="page">
    <Link to="/settings">← Settings</Link>
    <h1>Mailbox test</h1>
    {batch.isPending && <p>Checking sender…</p>}
    {batch.isError && <p role="alert">Start the mailbox test launcher and sign in as its owner on localhost.</p>}
    {control.isError && <p role="alert">{control.error.message}</p>}
    {data && !data.sizes && <p role="alert">Restart the mailbox test launcher to enable additional batches.</p>}
    {data?.sizes && <div className="card mailbox test-batch">
      <h2>GPT-OSS 20B · {data.archived + data.sent} emails sent overall</h2>
      <p>To <strong>{data.recipient}</strong></p>
      {!data.connected && <p role="alert">Connect this receiving account in Settings before starting or resuming.</p>}
      {data.sender && <>
        <p>From {data.sender}</p>
        <progress max={data.total} value={data.sent} aria-label="Emails sent" />
        <p>{data.generated} generated · {data.sent} of {data.total} sent</p>
        <p>{data.acknowledged} Gmail notifications acknowledged since the batch started. One notification can cover several changes.</p>
        <strong role="status">{labels[data.status]}</strong>
        {['sending', 'running'].includes(data.status) && button('pause', 'Pause after current operation')}
        {data.connected && ['paused', 'generation_failed'].includes(data.status) && button('resume', 'Resume batch')}
        {data.status === 'uncertain' && <>
          <p>Search the sender’s Sent folder for <code>{data.marker}</code>. Verify delivery before choosing. A retry can send a duplicate.</p>
          {button('delivered', 'I verified it was sent')}
          {button('retry', 'I verified it was not sent')}
        </>}
      </>}
      {['idle', 'reauthorize', 'complete'].includes(data.status) && data.connected && <form key={data.batchId} onSubmit={event => {
        event.preventDefault()
        control.mutate({ action: 'authorize', sender: String(new FormData(event.currentTarget).get('sender')) })
      }}>
        <h3>{resume ? 'Resume this batch' : 'Start a new batch'}</h3>
        {!resume && <>
          <label>Additional emails
            <select value={size} onChange={event => setSize(Number(event.target.value))}>
              {data.sizes.map(count => <option key={count} value={count}>{count} more · {data.archived + data.sent + count} total</option>)}
            </select>
          </label>
          {data.status === 'complete' && <p>Previous samples stay saved. A new batch gets its own markers and progress.</p>}
        </>}
        {failed && <p role="alert">Authorization failed. Select the entered sender and allow sending mail.</p>}
        <label>Sender Gmail address
          <input type="email" required name="sender" autoComplete="off" placeholder="sender@gmail.com"
            defaultValue={data.sender} readOnly={resume} />
        </label>
        <p>Google approval starts automatic generation and sending. Keep the launcher running. Closing this tab or signing out won’t stop the batch.</p>
        <button disabled={control.isPending}>{resume ? 'Authorize and resume' : `Authorize and send ${size} emails`}</button>
      </form>}
    </div>}
  </section>
}
