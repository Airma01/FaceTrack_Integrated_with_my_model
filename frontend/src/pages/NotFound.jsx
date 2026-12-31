import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router-dom'

export default function NotFound() {
  return <main className="not-found"><div className="not-found-code">404</div><h1>Page not found</h1><p>The page you’re looking for doesn’t exist or may have moved.</p><Link className="button button-primary" to="/"><ArrowLeft size={16} /> Return to dashboard</Link></main>
}
