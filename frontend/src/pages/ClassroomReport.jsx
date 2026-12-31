import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import { getClassroomReport } from '../services/reportService'
export default function ClassroomReport(){const {classroomId}=useParams();const [data,setData]=useState(null);const [error,setError]=useState('');const load=()=>getClassroomReport(classroomId).then(setData).catch(e=>setError(e.userMessage||'Classroom report failed.'));useEffect(()=>{load()},[classroomId]);return <><PageHeader eyebrow="CLASSROOM REPORT" title={data?.classroom_name||'Classroom attendance'} description={data?`${data.total_students} active students · ${data.finalized_sessions} finalized sessions`:''}/>{error&&<ErrorMessage message={error} onRetry={load}/ >}{data&&<div className="report-stats">{[['Attendance rate',`${data.attendance_percentage}%`],['Present',data.present],['Late',data.late],['Absent',data.absent],['Excused',data.excused]].map(([k,v])=><article className="report-stat" key={k}><span>{k}</span><strong>{v}</strong></article>)}</div>}</>}
