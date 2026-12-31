import { useCallback, useEffect, useRef, useState } from 'react'
import { Camera, CameraOff, RefreshCw } from 'lucide-react'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import { listClassrooms } from '../services/classroomService'
import { listAttendanceSessions } from '../services/attendanceSessionService'
import { getLiveResults, getRecognitionStatistics, recognizeFrame } from '../services/attendanceRecognitionService'

const intervalMs = 1100
export default function LiveAttendance() {
  const videoRef = useRef(null); const streamRef = useRef(null); const timerRef = useRef(null); const busyRef = useRef(false); const controllerRef = useRef(null)
  const processFrameRef = useRef(null)
  const [rooms, setRooms] = useState([]); const [sessions, setSessions] = useState([]); const [roomId, setRoomId] = useState(''); const [sessionId, setSessionId] = useState('')
  const [running, setRunning] = useState(false); const [processing, setProcessing] = useState(false); const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const [faces, setFaces] = useState([]); const [frameSize, setFrameSize] = useState({ width: 640, height: 360 }); const [rows, setRows] = useState([]); const [stats, setStats] = useState(null)
  const selectedSession = sessions.find((s) => String(s.id) === String(sessionId))
  const refreshData = useCallback(async (id) => {
    const [page, counts] = await Promise.all([getLiveResults(id), getRecognitionStatistics(id)])
    setRows(page.items || []); setStats(counts)
  }, [])
  useEffect(() => { listClassrooms({ limit: 100 }).then((r) => setRooms(r.items || [])).catch((e) => setError(e.userMessage || 'Classrooms could not be loaded.')) }, [])
  useEffect(() => { if (roomId) listAttendanceSessions({ classroom_id: roomId, status: 'active', limit: 100 }).then((r) => setSessions(r.items || [])).catch((e) => setError(e.userMessage || 'Sessions could not be loaded.')) }, [roomId])
  const stopCamera = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current)
    controllerRef.current?.abort(); controllerRef.current = null
    streamRef.current?.getTracks().forEach((track) => track.stop()); streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    busyRef.current = false; setRunning(false); setProcessing(false)
  }, [])
  useEffect(() => () => stopCamera(), [stopCamera])
  const processFrame = useCallback(async () => {
    if (!streamRef.current || busyRef.current || !videoRef.current) return
    const video = videoRef.current
    if (video.readyState < 2 || !video.videoWidth) { timerRef.current = setTimeout(() => processFrameRef.current?.(), intervalMs); return }
    busyRef.current = true; setProcessing(true)
    const canvas = document.createElement('canvas'); const scale = Math.min(1, 640 / video.videoWidth)
    canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale)
    setFrameSize({ width: canvas.width, height: canvas.height })
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
    try {
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.68))
      if (!blob) throw new Error('Could not capture a camera frame.')
      const controller = new AbortController(); controllerRef.current = controller
      const result = await recognizeFrame(sessionId, blob, controller.signal)
      setFaces(result.results || []); setError('')
      await refreshData(sessionId)
    } catch (e) { if (e.code !== 'ERR_CANCELED' && e.name !== 'CanceledError') setError(e.userMessage || e.message || 'Frame recognition failed.') }
    finally { busyRef.current = false; controllerRef.current = null; setProcessing(false); if (streamRef.current) timerRef.current = setTimeout(() => processFrameRef.current?.(), intervalMs) }
  }, [refreshData, sessionId])
  useEffect(() => { processFrameRef.current = processFrame }, [processFrame])
  const startCamera = async () => {
    setError(''); setNotice('')
    if (!sessionId || selectedSession?.status !== 'active') { setError('Choose an active attendance session first.'); return }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 960 }, height: { ideal: 540 } }, audio: false })
      streamRef.current = stream; videoRef.current.srcObject = stream; await videoRef.current.play(); setRunning(true); await refreshData(sessionId); timerRef.current = setTimeout(() => processFrameRef.current?.(), 250)
    } catch (e) { stopCamera(); setError(e.name === 'NotAllowedError' ? 'Camera permission was denied. Allow camera access in your browser settings.' : e.message || 'Camera could not be started.') }
  }
  const chooseRoom = (value) => { stopCamera(); setSessions([]); setSessionId(''); setStats(null); setRows([]); setRoomId(value) }
  const chooseSession = (value) => { stopCamera(); setSessionId(value); setFaces([]); setStats(null); setRows([]) }
  return <><PageHeader eyebrow="ATTENDANCE" title="Live attendance" description="Recognize enrolled students in an active classroom session." />
    {error && <ErrorMessage message={error} onRetry={() => setError('')} />}{notice && <div className="notice-success">{notice}</div>}
    <section className="panel live-controls"><label className="field"><span>Classroom</span><select value={roomId} onChange={(e) => chooseRoom(e.target.value)} disabled={running}><option value="">Select classroom</option>{rooms.map((r) => <option key={r.id} value={r.id}>{r.class_name} · {r.section}</option>)}</select></label><label className="field"><span>Active session</span><select value={sessionId} onChange={(e) => chooseSession(e.target.value)} disabled={!roomId || running}><option value="">Select active session</option>{sessions.map((s) => <option key={s.id} value={s.id}>{s.session_name} · {s.session_date}</option>)}</select></label><div className="live-actions">{running ? <button className="button button-danger" onClick={stopCamera}><CameraOff size={16}/> Stop camera</button> : <button className="button button-primary" onClick={startCamera} disabled={!sessionId}><Camera size={16}/> Start camera</button>}<button className="button button-secondary" onClick={() => sessionId && refreshData(sessionId)} disabled={!sessionId}><RefreshCw size={15}/> Refresh</button></div></section>
    {selectedSession && <p className="form-hint live-session-hint">{selectedSession.classroom_name} · {selectedSession.session_name} · {selectedSession.status}</p>}
    <div className="live-layout"><section className="panel camera-panel"><div className="camera-stage"><video ref={videoRef} muted playsInline />{!running && <div className="camera-placeholder"><Camera size={30}/><span>Camera preview appears here</span></div>}{faces.map((f, i) => { const b = f.bbox || []; const vw = frameSize.width; const vh = frameSize.height; return b.length === 4 && <div key={`${i}-${f.student?.id || f.status}`} className={`face-overlay face-${f.status}`} style={{ left: `${b[0] / vw * 100}%`, top: `${b[1] / vh * 100}%`, width: `${(b[2] - b[0]) / vw * 100}%`, height: `${(b[3] - b[1]) / vh * 100}%` }}><span>{f.student?.full_name || f.status}</span></div> })}</div><div className="camera-footer"><span className={running ? 'live-indicator' : ''}>{running ? 'Camera active' : 'Camera stopped'}</span>{processing && <span>Processing frame…</span>}</div></section>
      <section className="panel"><div className="panel-heading"><div><div className="eyebrow">SESSION COUNTS</div><h2>Live statistics</h2></div></div><div className="summary-grid"><Summary label="Class students" value={stats?.total_students ?? '—'}/><Summary label="Recognized" value={stats?.recognized_students ?? '—'}/><Summary label="Present" value={stats?.present_students ?? '—'}/><Summary label="Late" value={stats?.late_students ?? '—'}/><Summary label="Unknown faces" value={stats?.unknown_faces_detected ?? '—'}/></div><div className="face-results">{faces.length ? faces.map((f, i) => <div className="face-result" key={i}><span className={`status-badge status-${f.status === 'recognized' ? (f.attendance_status || 'present') : 'cancelled'}`}>{f.status.replace('_', ' ')}</span><strong>{f.student?.full_name || f.message}</strong>{f.student?.student_code && <small>{f.student.student_code}</small>}{f.similarity != null && <small>Cosine similarity: {f.similarity.toFixed(3)}</small>}</div>) : <p className="muted-copy">Recognition results will appear here.</p>}</div></section></div>
    <section className="panel table-panel"><div className="panel-heading"><div><div className="eyebrow">RECORDED ATTENDANCE</div><h2>Students checked in</h2></div><span className="table-total">{rows.length} records</span></div><AttendanceTable rows={rows}/></section>
  </>
}
function Summary({ label, value }) { return <div className="summary-tile"><span>{label}</span><strong>{value}</strong></div> }
function AttendanceTable({ rows }) { return rows.length ? <div className="table-scroll"><table><thead><tr><th>Student</th><th>Code</th><th>Check-in</th><th>Status</th><th>Method</th></tr></thead><tbody>{rows.map((r) => <tr key={r.id}><td>{r.student_name}</td><td>{r.student_code}</td><td>{r.check_in_time ? new Date(r.check_in_time).toLocaleTimeString() : '—'}</td><td><span className={`status-badge status-${r.status}`}>{r.status}</span></td><td>{r.recognition_method}</td></tr>)}</tbody></table></div> : <p className="muted-copy">No attendance has been recorded in this session yet.</p> }
