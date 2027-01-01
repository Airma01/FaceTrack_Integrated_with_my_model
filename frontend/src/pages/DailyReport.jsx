import { useCallback, useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, Download } from 'lucide-react'
import { Link } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import { listClassrooms } from '../services/classroomService'
import { downloadReport, getDailyReport } from '../services/reportService'

const PAGE_SIZE = 50
const STATUS_LABELS = { present: 'Present', late: 'Late', absent: 'Absent', excused: 'Excused' }
const localToday = () => {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

export default function DailyReport() {
  const [date, setDate] = useState(localToday)
  const [classroomId, setClassroomId] = useState('')
  const [status, setStatus] = useState('')
  const [classrooms, setClassrooms] = useState([])
  const [data, setData] = useState(null)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try { setData(await getDailyReport({ session_date: date, classroom_id: classroomId || undefined,
      status: status || undefined, limit: PAGE_SIZE, offset })) }
    catch (requestError) { setError(requestError.userMessage || 'Daily attendance report could not be loaded.') }
    finally { setLoading(false) }
  }, [date, classroomId, status, offset])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    let active = true
    listClassrooms({ limit: 100 }).then((result) => {
      if (active) setClassrooms(result.items || [])
    }).catch(() => { if (active) setClassrooms([]) })
    return () => { active = false }
  }, [])

  const updateFilter = (setter) => (event) => {
    setter(event.target.value)
    setOffset(0)
  }
  const exportFile = async (format) => {
    setExporting(true)
    setError('')
    try { await downloadReport(format, { session_date: date, classroom_id: classroomId || undefined, status: status || undefined }) }
    catch (requestError) { setError(requestError.userMessage || `Attendance report ${format.toUpperCase()} export failed.`) }
    finally { setExporting(false) }
  }

  const totalPages = Math.max(1, Math.ceil((data?.total || 0) / PAGE_SIZE))
  const page = Math.floor(offset / PAGE_SIZE)
  const scope = [date, classroomId ? classrooms.find((item) => String(item.id) === String(classroomId))?.class_name : 'all classrooms',
    status ? STATUS_LABELS[status].toLowerCase() : 'all statuses'].filter(Boolean).join(' · ')

  return <>
    <PageHeader eyebrow="REPORTS" title="Daily attendance" description="Review finalized attendance records and export the filtered report." action={<div className="button-row"><button className="button button-secondary" disabled={exporting} onClick={() => exportFile('csv')}><Download size={15} />{exporting ? 'Exporting…' : 'Export CSV'}</button><button className="button button-primary" disabled={exporting} onClick={() => exportFile('pdf')}><Download size={15} />Export PDF</button></div>} />
    {error && <ErrorMessage message={error} onRetry={load} />}
    <section className="panel filters-panel attendance-report-filters">
      <label className="field"><span>Date</span><input type="date" value={date} onChange={updateFilter(setDate)} /></label>
      <label className="field"><span>Classroom</span><select value={classroomId} onChange={updateFilter(setClassroomId)}><option value="">All classrooms</option>{classrooms.map((room) => <option key={room.id} value={room.id}>{room.class_name} · {room.section}</option>)}</select></label>
      <label className="field"><span>Attendance status</span><select value={status} onChange={updateFilter(setStatus)}><option value="">All statuses</option>{Object.entries(STATUS_LABELS).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
    </section>
    {data?.summary && <div className="report-stats daily-report-stats">{[['Total records', data.summary.total], ...Object.entries(STATUS_LABELS).map(([key, label]) => [label, data.summary[key] ?? 0])].map(([label, value]) => <article className="report-stat" key={label}><span>{label}</span><strong>{value}</strong></article>)}</div>}
    <section className="panel table-panel">
      <div className="panel-heading"><div><div className="eyebrow">FINALIZED SESSIONS</div><h2>Attendance records</h2><p className="report-scope">{scope}</p></div><span className="table-total">{data?.total ?? 0} records</span></div>
      {loading ? <p className="muted-copy report-loading">Loading attendance report…</p> : <ReportRows data={data} />}
      <div className="table-footer"><span>{data?.total ? `Showing ${offset + 1}–${Math.min(offset + PAGE_SIZE, data.total)} of ${data.total}` : '0 records'}</span><div className="pagination"><button className="button button-secondary button-small" disabled={page === 0 || loading} onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}><ChevronLeft size={14} /> Previous</button><span>Page {page + 1} of {totalPages}</span><button className="button button-secondary button-small" disabled={page + 1 >= totalPages || loading} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Next <ChevronRight size={14} /></button></div></div>
    </section>
  </>
}

export function ReportRows({ data }) {
  return data?.items?.length ? <div className="table-scroll"><table><thead><tr><th>Student</th><th>Classroom</th><th>Session</th><th>Check-in</th><th>Status</th><th>Method</th></tr></thead><tbody>{data.items.map((row) => <tr key={row.id}><td><Link className="table-link" to={`/reports/student/${row.student_id}`}>{row.student_name}</Link><small className="table-subtitle">{row.student_code}</small></td><td><Link to={`/reports/classroom/${row.classroom_id}`}>{row.classroom_name}</Link></td><td>{row.session_date}<small className="table-subtitle">{row.session_name}</small></td><td>{row.check_in_time ? new Date(row.check_in_time).toLocaleTimeString() : '—'}</td><td><span className={`status-badge status-${row.status}`}>{row.status}</span></td><td>{row.recognition_method || '—'}</td></tr>)}</tbody></table></div>
    : <p className="muted-copy report-empty">{data ? <>No finalized attendance records match these filters. Completed sessions appear in reports after they are reviewed and finalized. <Link to="/reports">Check report status</Link>.</> : 'Attendance report is not available.'}</p>
}
