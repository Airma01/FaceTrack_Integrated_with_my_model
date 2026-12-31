import { useCallback, useEffect, useState } from 'react'
import { ArrowRight, CalendarCheck2, Check, GraduationCap, Layers3, UsersRound, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import api from '../services/api'
import PageHeader from '../components/common/PageHeader'
import Loading from '../components/common/Loading'
import ErrorMessage from '../components/common/ErrorMessage'
import { useAuth } from '../context/AuthContext'

const TODAY_LABEL = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric' }).format(new Date())

const cards = [
  { key: 'total_active_students', label: 'Active students', icon: GraduationCap, tone: 'blue' },
  { key: 'total_classrooms', label: 'Classrooms', icon: Layers3, tone: 'violet' },
  { key: 'today_attendance_count', label: "Today's attendance", icon: CalendarCheck2, tone: 'amber' },
  { key: 'today_present_count', label: 'Present', icon: Check, tone: 'green' },
  { key: 'today_late_count', label: 'Late', icon: UsersRound, tone: 'orange' },
  { key: 'today_absent_count', label: 'Absent', icon: X, tone: 'red' },
]

export default function Dashboard() {
  const { user } = useAuth()
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const load = useCallback(async () => {
    setLoading(true); setError('')
    try { setSummary((await api.get('/dashboard/summary')).data) }
    catch (err) { setError(err.userMessage || 'Dashboard data could not be loaded.') }
    finally { setLoading(false) }
  }, [])
  useEffect(() => { load() }, [load])

  return <>
    <PageHeader eyebrow="OVERVIEW · TODAY" title={`Good day, ${user?.full_name?.split(' ')[0] || 'there'}.`} description={`${TODAY_LABEL} · Here’s the school attendance at a glance.`} />
    <ErrorMessage message={error} onRetry={load} />
    {loading ? <Loading label="Loading dashboard" /> : summary && <>
      <section className="stats-grid" aria-label="Attendance summary">{cards.map(({ key, label, icon: Icon, tone }) => <article className="stat-card" key={key}><div className={`stat-icon stat-${tone}`}><Icon size={19} strokeWidth={1.9} /></div><span className="stat-label">{label}</span><strong className="stat-value">{summary[key] ?? 0}</strong><span className="stat-caption">Live database count</span></article>)}</section>
      <div className="dashboard-lower"><section className="panel quick-panel"><div className="panel-heading"><div><div className="eyebrow">GET STARTED</div><h2>Quick actions</h2></div></div><div className="quick-actions">{user?.role === 'admin' && <Link to="/students/new" className="quick-action"><span className="quick-action-icon"><GraduationCap size={19} /></span><span><strong>Add a student</strong><small>Create a student profile</small></span><ArrowRight size={16} /></Link>}<Link to="/students" className="quick-action"><span className="quick-action-icon"><UsersRound size={19} /></span><span><strong>Browse students</strong><small>Search and review records</small></span><ArrowRight size={16} /></Link></div></section>
      <section className="panel today-panel"><div className="panel-heading"><div><div className="eyebrow">LIVE SNAPSHOT</div><h2>Today’s activity</h2></div><span className="live-pill"><span /> Live</span></div><div className="activity-line"><span className="activity-dot" /><div><strong>{summary.today_attendance_count} attendance records</strong><small>Recorded for today’s sessions</small></div></div><div className="activity-breakdown"><div><span>Present</span><strong>{summary.today_present_count}</strong></div><div><span>Late</span><strong>{summary.today_late_count}</strong></div><div><span>Absent</span><strong>{summary.today_absent_count}</strong></div></div><small className="activity-foot">Recent activity will appear when an activity feed is available.</small></section></div>
    </>}
  </>
}
