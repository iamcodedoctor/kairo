import { Link } from "react-router-dom"
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiGet } from '../lib/api'
import type { components } from '../lib/schema'
import './EvaluationPage.css'

type Run = { model: string; suite: string; prompt: string }
type Score = number | null
type Report = Run & {
  run_id?: string
  total: number
  accuracy: Score
  median: Score
  p95: Score
  counts: Record<string, number>
  classes: Record<
    string,
    { n: number; correct: number; precision: Score; recall: Score; f1: Score }
  >
  entities: Record<string, { correct: number; total: number; unsupported: number }>
  errors: {
    id: string
    subject: string
    body: string
    predicted: string
    expected: string
    actual: string
    evidence: string
    fields: string[]
  }[]
}
type Board = {
  models: string[]
  prompts: string[]
  splits: Record<string, number>
  active: Run | null
  failure: string | null
  reports: Report[]
}

const pct = (value: Score) => (value === null ? '—' : (value * 100).toFixed(1) + '%')
const seconds = (value: Score) => (value === null ? '—' : value.toFixed(2) + 's')
const name = (value: string) => value.replaceAll('_', ' ')

function Breakdown({ report }: { report: Report }) {
  return (
    <section className="card">
      <h2>
        {report.model} · {report.prompt}
      </h2>
      <p>
        {report.counts.raw_correct} correct labels · {report.counts.correct} accepted ·{' '}
        {report.counts.review} sent to review · {report.counts.invalid} invalid outputs ·{' '}
        {report.counts.unsupported} unsupported quotes
      </p>
      <div className="eval-scroll">
        <table>
          <thead>
            <tr>
              <th>Category</th>
              <th>Correct</th>
              <th>Precision</th>
              <th>Recall</th>
              <th>F1</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(report.classes).map(([key, row]) => (
              <tr key={key}>
                <th>{name(key)}</th>
                <td>
                  {row.correct}/{row.n}
                </td>
                <td>{pct(row.precision)}</td>
                <td>{pct(row.recall)}</td>
                <td>{pct(row.f1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {Object.entries(report.entities).map(([field, row]) => (
        <p key={field}>
          {name(field)} · {row.correct ?? 0}/{row.total ?? 0} exact matches on eligible examples ·{' '}
          {row.unsupported ?? 0} unsupported values
        </p>
      ))}
      <h3>Inspect mismatches ({report.errors.length})</h3>
      {report.errors.map((item) => (
        <details key={item.id}>
          <summary>
            {name(item.expected)} → {name(item.actual)} · {item.subject}
          </summary>
          <p>{item.body}</p>
          <p>
            Prediction · {name(item.predicted)} {item.evidence && <> · “{item.evidence}”</>}
          </p>
          {item.fields.length > 0 && <p>Unsupported fields · {item.fields.join(', ')}</p>}
        </details>
      ))}
    </section>
  )
}

export default function EvaluationPage() {
  const cache = useQueryClient()
  const session = cache.getQueryData<components['schemas']['Session']>(['session'])
  const [suite, setSuite] = useState('development')
  const [choice, setChoice] = useState('')
  const board = useQuery({
    queryKey: ['evaluation', session?.user?.id, suite],
    queryFn: ({ signal }) => apiGet<Board>(`/evaluation/?suite=${suite}`, signal),
    refetchInterval: (query) => (query.state.data?.active ? 4000 : 30000),
    retry: false,
  })
  const start = useMutation({
    mutationFn: async (run: Run) => {
      const response = await fetch('/api/v1/evaluation/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': session?.csrfToken ?? '' },
        body: JSON.stringify(run),
      })
      if (!response.ok) throw new Error('Check the dataset and active run.')
      setChoice(run.model + run.prompt)
      await board.refetch()
    },
  })
  const data = board.data
  if (!data)
    return (
      <p role="status">
        {board.isError
          ? 'Start the evaluation launcher with the dataset owner account.'
          : 'Loading local results…'}
      </p>
    )
  const runs = data.reports
    .filter((r) => r.suite === suite)
    .sort((a, b) => (b.accuracy ?? 0) - (a.accuracy ?? 0))
  const selected =
    runs.find((r) => (r.run_id ?? r.model) === choice || r.model + r.prompt === choice) ?? runs[0]
  function download() {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify(
            runs.map((r) => ({ ...r, errors: undefined })),
            null,
            2,
          ),
        ],
        { type: 'application/json' },
      ),
    )
    a.download = 'kairo-' + suite + '.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
  return (
    <section className="page evaluation">
      <h1>AI evaluation</h1>
      <Link to="/evaluation/history">Explore application histories →</Link>
      <p>300 synthetic emails · Provisional labels · Local Ollama</p>
      <form
        className="card"
        onSubmit={(event) => {
          event.preventDefault()
          const form = new FormData(event.currentTarget)
          start.mutate({
            suite,
            model: String(form.get('model')),
            prompt: String(form.get('prompt')),
          })
        }}
      >
        <div className="eval-controls">
          <label>
            Dataset
            <select value={suite} onChange={(e) => setSuite(e.target.value)}>
              {Object.entries(data.splits).map(([key, count]) => (
                <option key={key} value={key}>
                  {key} · {count}
                </option>
              ))}
            </select>
          </label>
          <label>
            Model
            <select name="model" defaultValue="qwen3:8b">
              {data.models.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
          <label>
            Prompt
            <select name="prompt" defaultValue="v2">
              {data.prompts.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </label>
          <button disabled={!!data.active || start.isPending}>Run or resume</button>
        </div>
        <p>
          Completed predictions are reused. Model scores require a correct label and an exact quote.
          “+ rules” checks for multiple roles and candidate replies using the same predictions.
        </p>
        {suite === 'test' && (
          <p>Reserve this split for final checks. Avoid tuning prompts on its errors.</p>
        )}
        {data.active && (
          <p role="status">
            Running {data.active.model} · {data.active.suite} · {data.active.prompt}
          </p>
        )}
        {(data.failure || start.isError) && (
          <p role="alert">Run stopped. Check Ollama and the evaluation worker. {data.failure}</p>
        )}
      </form>
      <section className="card">
        <h2>Compare runs</h2>
        <p>
          Only two clear non-job emails appear in this dataset. Discovery precision needs a separate
          benchmark.
        </p>
        <div className="eval-scroll">
          <table>
            <thead>
              <tr>
                <th>Run</th>
                <th>Scored</th>
                <th>Accuracy</th>
                <th>False offers or rejections</th>
                <th>Median</th>
                <th>p95</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id ?? r.model} className={selected === r ? 'selected' : ''}>
                  <th>
                    <button onClick={() => setChoice(r.run_id ?? r.model)}>
                      {r.model} · {r.prompt}
                    </button>
                  </th>
                  <td>
                    {r.counts.n}/{r.total}
                  </td>
                  <td>{pct(r.accuracy)}</td>
                  <td>{r.counts.unsafe_terminal}</td>
                  <td>{seconds(r.median)}</td>
                  <td>{seconds(r.p95)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <button onClick={download}>Export scores</button>
      </section>
      {selected && <Breakdown report={selected} />}
    </section>
  )
}
