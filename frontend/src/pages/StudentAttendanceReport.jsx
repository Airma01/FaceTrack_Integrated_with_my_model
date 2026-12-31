import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import { getStudentReport } from '../services/reportService'
import { ReportRows } from './DailyReport'
export default function StudentAttendanceReport(){const {studentId}=useParams();const [data,setData]=useState(null);const [error,setError]=useState('');const load=()=>getStudentReport(studentId).then(setData).catch(e=>setError(e.userMessage||'Student report failed.'));useEffect(()=>{load()},[studentId]);return <><PageHeader eyebrow="STUDENT REPORT" title={data?.student_name||'Student attendance'} description={data?`${data.student_code} · ${data.total_sessions} finalized sessions`:''}/>{error&&<ErrorMessage message={error} onRetry={load}/ >}{data&&<><div className="report-stats">{[['Attendance rate',`${data.attendance_percentage}%`],['Present',data.present],['Late',data.late],['Absent',data.absent],['Excused',data.excused]].map(([k,v])=><article className="report-stat" key={k}><span>{k}</span><strong>{v}</strong></article>)}</div><ReportRows data={{items:data.history}}/></>}</>}
