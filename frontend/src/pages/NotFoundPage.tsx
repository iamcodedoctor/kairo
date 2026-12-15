import { Link } from 'react-router-dom'

export default function NotFoundPage() {
  return (
    <section className="page">
      <header className="page-header">
        <h1>Page not found</h1>
        <p>The requested page does not exist.</p>
      </header>

      <Link to="/">Return to dashboard</Link>
    </section>
  )
}