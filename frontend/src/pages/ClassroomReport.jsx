import { useCallback, useEffect, useState } from 'react'
import { Download } from 'lucide-react'
import { useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import { getClassroomReport, getDailyReport, downloadReport } from '../services/reportService'
import { ReportRows } from './DailyReport'

const localToday = () => {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

export default function ClassroomReport() {
  const { classroomId } = useParams()
  const [date, setDate] = useState(localToday)
  const [data, setData] = useState(null)
  const [daily, setDaily] = useState(null)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState(false)

  const load = useCallback(async () => {
    setError('')
    try {
      const [classroom, attendance] = await Promise.all([
        getClassroomReport(classroomId),
        getDailyReport({ classroom_id: classroomId, session_date: date, limit: 500 }),
      ])
      setData(classroom)
      setDaily(attendance)
    } catch (requestError) {
      setError(requestError.userMessage || 'Classroom attendance report could not be loaded.')
    }
  }, [classroomId, date])

  useEffect(() => { load() }, [load])

  const exportFile = async (format) => {
    setExporting(true)
    setError('')
    try {
      await downloadReport(format, { classroom_id: classroomId, session_date: date })
    } catch (requestError) {
      setError(requestError.userMessage || `Classroom report ${format.toUpperCase()} export failed.`)
    } finally {
      setExporting(false)
    }
  }

  const summary = daily?.summary
  return <>
    <PageHeader eyebrow="CLASSROOM REPORT" title={data?.classroom_name || 'Classroom attendance'}
      description={data ? `${data.total_students} active students · ${data.finalized_sessions} finalized sessions` : 'Attendance summary and records for one classroom.'}
      action={<div className="button-row">
        <button className="button button-secondary" disabled={exporting} onClick={() => exportFile('csv')}><Download size={15} />Export CSV</button>
        <button className="button button-primary" disabled={exporting} onClick={() => exportFile('pdf')}><Download size={15} />Export PDF</button>
      </div>} />
    {error && <ErrorMessage message={error} onRetry={load} />}
    {data && <>
      <div className="report-stats">
        {[
          ['Overall attendance rate', `${data.attendance_percentage}%`],
          ['Present', data.present], ['Late', data.late], ['Absent', data.absent], ['Excused', data.excused],
        ].map(([label, value]) => <article className="report-stat" key={label}><span>{label}</span><strong>{value}</strong></article>)}
      </div>
      <section className="panel filters-panel attendance-report-filters classroom-report-filters">
        <label className="field"><span>Session date</span><input type="date" value={date} onChange={(event) => setDate(event.target.value)} /></label>
      </section>
      <section className="panel table-panel">
        <div className="panel-heading">
          <div><div className="eyebrow">CLASSROOM ATTENDANCE</div><h2>Records for {date}</h2>
            {summary && <p className="report-scope">{summary.total} records · {summary.present} present · {summary.late} late · {summary.absent} absent · {summary.excused} excused</p>}
          </div>
          <span className="table-total">{daily?.total ?? 0} records</span>
        </div>
        <ReportRows data={daily} />
      </section>
    </>}
  </>
}
