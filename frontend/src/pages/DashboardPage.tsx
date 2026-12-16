import { useHealth } from "../features/health/hooks"

export default function DashboardPage() {
    const {
        data,
        isPending,
        isError,
        isFetching,
        fetchStatus,
        refetch
    } = useHealth() 

    return (
    <section className="page">
      <header className="page-header">
        <h1>Dashboard</h1>
        <p>No applications yet. Your recruitment timeline will appear here.</p>
      </header>
      <section className="card">
        <h2>Backend connection</h2>

        <p role="status">
          {fetchStatus === 'paused'
            ? 'Offline'
            : isPending
              ? 'Checking connection…'
              : isError
                ? 'Backend unavailable'
                : data?.status === 'ok'
                  ? 'Connected to Django'
                  : 'Unknown status'}
        </p>

        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
        >
          {isFetching ? 'Checking…' : 'Check connection'}
        </button>
      </section>
    </section>
  )
}