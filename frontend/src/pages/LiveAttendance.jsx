import { useCallback, useEffect, useRef, useState } from 'react'
import { Camera, CameraOff, RefreshCw } from 'lucide-react'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import { listClassrooms } from '../services/classroomService'
import { listAttendanceSessions } from '../services/attendanceSessionService'
import { getLiveResults, getRecognitionStatistics, recognizeFrame } from '../services/attendanceRecognitionService'

const FRAME_WIDTH = 960
const FRAME_INTERVAL_MS = 1100

export default function LiveAttendance() {
  const videoRef = useRef(null)
  const stageRef = useRef(null)
  const canvasRef = useRef(null)
  const streamRef = useRef(null)
  const timerRef = useRef(null)
  const busyRef = useRef(false)
  const controllerRef = useRef(null)
  const processFrameRef = useRef(null)
  const frameGenerationRef = useRef(0)
  const [rooms, setRooms] = useState([])
  const [sessions, setSessions] = useState([])
  const [roomId, setRoomId] = useState('')
  const [sessionId, setSessionId] = useState('')
  const [running, setRunning] = useState(false)
  const [processing, setProcessing] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [faces, setFaces] = useState([])
  const [frameSize, setFrameSize] = useState({ width: FRAME_WIDTH, height: 360 })
  const [rows, setRows] = useState([])
  const [stats, setStats] = useState(null)
  const selectedSession = sessions.find((item) => String(item.id) === String(sessionId))

  const refreshData = useCallback(async (id) => {
    const [page, counts] = await Promise.all([getLiveResults(id), getRecognitionStatistics(id)])
    setRows(page.items || [])
    setStats(counts)
  }, [])

  const drawOverlay = useCallback(() => {
    const canvas = canvasRef.current
    const stage = stageRef.current
    if (!canvas || !stage) return
    const rect = stage.getBoundingClientRect()
    const video = videoRef.current
    const videoRect = video?.getBoundingClientRect() || rect
    const dpr = window.devicePixelRatio || 1
    canvas.width = Math.max(1, Math.round(rect.width * dpr))
    canvas.height = Math.max(1, Math.round(rect.height * dpr))
    canvas.style.width = `${rect.width}px`
    canvas.style.height = `${rect.height}px`
    const context = canvas.getContext('2d')
    context.setTransform(dpr, 0, 0, dpr, 0, 0)
    context.clearRect(0, 0, rect.width, rect.height)
    if (!frameSize.width || !frameSize.height) return
    const scale = Math.min(videoRect.width / frameSize.width, videoRect.height / frameSize.height)
    const offsetX = videoRect.left - rect.left + (videoRect.width - frameSize.width * scale) / 2
    const offsetY = videoRect.top - rect.top + (videoRect.height - frameSize.height * scale) / 2
    context.save()
    context.beginPath()
    context.rect(0, 0, rect.width, rect.height)
    context.clip()
    context.lineWidth = 2
    context.font = '600 13px system-ui, sans-serif'
    context.textBaseline = 'bottom'
    faces.forEach((face) => {
      const box = face.bbox
      if (!Array.isArray(box) || box.length !== 4) return
      const x1 = Math.max(0, Math.min(frameSize.width, box[0]))
      const y1 = Math.max(0, Math.min(frameSize.height, box[1]))
      const x2 = Math.max(x1, Math.min(frameSize.width, box[2]))
      const y2 = Math.max(y1, Math.min(frameSize.height, box[3]))
      if (x2 <= x1 || y2 <= y1) return
      const x = offsetX + (frameSize.width - x2) * scale
      const y = offsetY + y1 * scale
      const width = (x2 - x1) * scale
      const height = (y2 - y1) * scale
      const color = face.status === 'recognized' || face.status === 'already_recorded'
        ? '#22c55e'
        : face.status === 'unknown' ? '#ef4444' : '#facc15'
      context.strokeStyle = color
      context.fillStyle = color
      context.strokeRect(x, y, width, height)
      const title = face.student?.full_name || (face.status === 'low_confidence' ? 'Uncertain match' : face.status.replaceAll('_', ' '))
      const label = face.similarity == null ? title : `${title} · ${face.similarity.toFixed(3)}`
      const labelWidth = context.measureText(label).width + 12
      const labelX = Math.min(Math.max(0, x), Math.max(0, rect.width - labelWidth))
      const labelY = y >= 25 ? y : Math.min(rect.height - 2, y + 23)
      context.fillRect(labelX, labelY - 21, Math.min(labelWidth, rect.width), 21)
      context.fillStyle = '#111827'
      context.fillText(label, labelX + 6, labelY - 5, Math.max(0, rect.width - labelX - 10))
    })
    context.restore()
  }, [faces, frameSize])

  useEffect(() => {
    drawOverlay()
    const stage = stageRef.current
    if (!stage) return undefined
    const observer = new ResizeObserver(drawOverlay)
    observer.observe(stage)
    window.addEventListener('resize', drawOverlay)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', drawOverlay)
    }
  }, [drawOverlay])

  useEffect(() => {
    listClassrooms({ limit: 100 })
      .then((result) => setRooms(result.items || []))
      .catch((requestError) => setError(requestError.userMessage || 'Classrooms could not be loaded.'))
  }, [])

  useEffect(() => {
    if (!roomId) return
    listAttendanceSessions({ classroom_id: roomId, status: 'active', limit: 100 })
      .then((result) => setSessions(result.items || []))
      .catch((requestError) => setError(requestError.userMessage || 'Attendance sessions could not be loaded.'))
  }, [roomId])

  const stopCamera = useCallback(() => {
    frameGenerationRef.current += 1
    if (timerRef.current) clearTimeout(timerRef.current)
    controllerRef.current?.abort()
    controllerRef.current = null
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    busyRef.current = false
    setRunning(false)
    setProcessing(false)
  }, [])

  useEffect(() => () => stopCamera(), [stopCamera])

  const processFrame = useCallback(async () => {
    const video = videoRef.current
    if (!streamRef.current || busyRef.current || !video) return
    if (video.readyState < 2 || !video.videoWidth) {
      timerRef.current = setTimeout(() => processFrameRef.current?.(), 200)
      return
    }
    busyRef.current = true
    setProcessing(true)
    const generation = frameGenerationRef.current
    const scale = Math.min(1, FRAME_WIDTH / video.videoWidth)
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale))
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale))
    setFrameSize({ width: canvas.width, height: canvas.height })
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
    try {
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.72))
      if (!blob) throw new Error('Could not capture a camera frame.')
      const controller = new AbortController()
      controllerRef.current = controller
      const result = await recognizeFrame(sessionId, blob, controller.signal)
      if (generation !== frameGenerationRef.current) return
      setFaces(result.results || [])
      setError('')
      const outcomes = result.results || []
      if (!outcomes.length) setNotice('No face detected.')
      else if (outcomes.length > 1) {
        const matched = outcomes.filter((face) => ['recognized', 'already_recorded'].includes(face.status)).length
        const recorded = outcomes.filter((face) => face.status === 'recognized').length
        const repeated = outcomes.filter((face) => face.status === 'already_recorded').length
        setNotice(`Processed ${outcomes.length} faces: ${matched} matched, ${recorded} newly recorded, ${repeated} already recorded.`)
      }
      else if (outcomes[0].status === 'recognized') setNotice(`Attendance recorded successfully: ${outcomes[0].student?.full_name || 'Student'}`)
      else if (outcomes[0].status === 'already_recorded') setNotice(`Already marked ${outcomes[0].attendance_status || 'present'}: ${outcomes[0].student?.full_name || 'Student'}`)
      else if (outcomes[0].status === 'unknown' || outcomes[0].status === 'low_confidence') setNotice('Unknown face - Not recorded')
      else setNotice(outcomes[0].message || 'Face detected - Recognition needs a clearer frame.')
      await refreshData(sessionId)
    } catch (requestError) {
      if (requestError.code !== 'ERR_CANCELED' && requestError.name !== 'CanceledError' && generation === frameGenerationRef.current) {
        const status = requestError.response?.status
        setError(status === 401 ? 'Your session expired. Sign in again to continue attendance.'
          : status === 409 ? requestError.userMessage || 'This attendance session is no longer active.'
            : requestError.code === 'ECONNABORTED' ? 'Recognition timed out. The camera is still running and will retry.'
              : requestError.response ? requestError.userMessage || 'Face recognition failed for this frame.'
                : 'Recognition service is unavailable. Check the backend connection.')
      }
    } finally {
      if (generation === frameGenerationRef.current) {
        busyRef.current = false
        controllerRef.current = null
        setProcessing(false)
        if (streamRef.current) timerRef.current = setTimeout(() => processFrameRef.current?.(), FRAME_INTERVAL_MS)
      }
    }
  }, [refreshData, sessionId])

  useEffect(() => { processFrameRef.current = processFrame }, [processFrame])

  const startCamera = async () => {
    setError('')
    setNotice('')
    if (!sessionId || selectedSession?.status !== 'active') {
      setError('Choose an active attendance session first.')
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setError('This browser does not support webcam access. Open the page in a current browser over HTTPS or localhost.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 960 }, height: { ideal: 540 } }, audio: false,
      })
      streamRef.current = stream
      videoRef.current.srcObject = stream
      await videoRef.current.play()
      setRunning(true)
    } catch (cameraError) {
      stopCamera()
      setError(cameraError.name === 'NotAllowedError' || cameraError.name === 'SecurityError'
        ? 'Camera permission was denied. Allow camera access in your browser settings.'
        : cameraError.name === 'NotReadableError' ? 'Camera is already in use or unavailable. Close other camera apps and try again.'
          : cameraError.message || 'Camera could not be started.')
      return
    }
    try {
      await refreshData(sessionId)
    } catch (requestError) {
      setError(requestError.response?.status === 401
        ? 'Your session expired. Sign in again to continue attendance.'
        : 'Camera started, but attendance data could not be loaded. Recognition will retry.')
    }
    timerRef.current = setTimeout(() => processFrameRef.current?.(), 250)
  }

  const chooseRoom = (value) => {
    stopCamera()
    setSessions([])
    setSessionId('')
    setStats(null)
    setRows([])
    setFaces([])
    setRoomId(value)
  }

  const chooseSession = (value) => {
    stopCamera()
    setSessionId(value)
    setFaces([])
    setStats(null)
    setRows([])
    setNotice('')
  }

  return <>
    <PageHeader eyebrow="ATTENDANCE" title="Live attendance" description="Recognize enrolled students in an active classroom session." />
    {error && <ErrorMessage message={error} onRetry={() => setError('')} />}
    {notice && <div className={notice.startsWith('Attendance recorded successfully') ? 'notice-success' : 'notice-info'} role="status">{notice}</div>}
    <section className="panel live-controls">
      <label className="field"><span>Classroom</span><select value={roomId} onChange={(event) => chooseRoom(event.target.value)} disabled={running}>
        <option value="">Select classroom</option>{rooms.map((room) => <option key={room.id} value={room.id}>{room.class_name} · {room.section}</option>)}
      </select></label>
      <label className="field"><span>Active session</span><select value={sessionId} onChange={(event) => chooseSession(event.target.value)} disabled={!roomId || running}>
        <option value="">Select active session</option>{sessions.map((session) => <option key={session.id} value={session.id}>{session.session_name} · {session.session_date}</option>)}
      </select></label>
      <div className="live-actions">
        {running ? <button className="button button-danger" onClick={stopCamera}><CameraOff size={16} /> Stop camera</button>
          : <button className="button button-primary" onClick={startCamera} disabled={!sessionId}><Camera size={16} /> Start camera</button>}
        <button className="button button-secondary" onClick={() => sessionId && refreshData(sessionId)} disabled={!sessionId}><RefreshCw size={15} /> Refresh</button>
      </div>
    </section>
    {selectedSession && <p className="form-hint live-session-hint">Selected session: {selectedSession.classroom_name} · {selectedSession.session_name} · {selectedSession.status}. Up to 4 faces are recognized per frame.</p>}
    <div className="live-layout">
      <section className="panel camera-panel">
        <div className="camera-stage" ref={stageRef}>
          <video ref={videoRef} muted playsInline />
          <canvas ref={canvasRef} className="live-detection-canvas" aria-hidden="true" />
          {!running && <div className="camera-placeholder"><Camera size={30} /><span>Camera preview appears here</span></div>}
        </div>
        <div className="camera-footer"><span className={running ? 'live-indicator' : ''}>{running ? 'Camera active' : 'Camera stopped'}</span>
          <span>{faces.length ? `${faces.length} face${faces.length === 1 ? '' : 's'} detected` : running ? 'No face detected' : 'Detection idle'}</span>
          {processing && <span>Recognizing…</span>}
        </div>
        <p className="camera-status" role="status">{processing ? 'Face detected - Recognizing…' : notice || 'Start the camera to detect faces.'}</p>
      </section>
      <section className="panel">
        <div className="panel-heading"><div><div className="eyebrow">SESSION COUNTS</div><h2>Live statistics</h2></div></div>
        <div className="summary-grid"><Summary label="Total students" value={stats?.total_students ?? '—'} /><Summary label="Present" value={stats?.present_students ?? '—'} /><Summary label="Late" value={stats?.late_students ?? '—'} /><Summary label="Absent" value={stats?.absent_students ?? '—'} /></div>
        <div className="face-results"><h3>Recently recognized</h3>{faces.length ? faces.map((face, index) => <div className="face-result" key={`${index}-${face.student?.id || face.status}`}>
          <span className={`status-badge status-${face.attendance_status || face.status}`}>{face.status.replaceAll('_', ' ')}</span>
          <strong>{face.student?.full_name || face.message}</strong>
          {face.student?.student_code && <small>{face.student.student_code}</small>}
          {face.similarity != null && <small>Similarity: {face.similarity.toFixed(3)}</small>}
          {face.attendance_status && <small>Attendance: {face.attendance_status}{face.check_in_time ? ` · ${new Date(face.check_in_time).toLocaleTimeString()}` : ''}</small>}
        </div>) : <p className="muted-copy">Recognition results will appear here.</p>}</div>
      </section>
    </div>
    <section className="panel table-panel"><div className="panel-heading"><div><div className="eyebrow">RECENT ATTENDANCE RECORDS</div><h2>Students checked in</h2></div><span className="table-total">{rows.length} records</span></div><AttendanceTable rows={rows} /></section>
  </>
}

function Summary({ label, value }) { return <div className="summary-tile"><span>{label}</span><strong>{value}</strong></div> }
function AttendanceTable({ rows }) {
  return rows.length ? <div className="table-scroll"><table><thead><tr><th>Student</th><th>Code</th><th>Check-in</th><th>Status</th><th>Method</th></tr></thead><tbody>{rows.map((row) => <tr key={row.id}><td>{row.student_name}</td><td>{row.student_code}</td><td>{row.check_in_time ? new Date(row.check_in_time).toLocaleTimeString() : '—'}</td><td><span className={`status-badge status-${row.status}`}>{row.status}</span></td><td>{row.recognition_method}</td></tr>)}</tbody></table></div>
    : <p className="muted-copy">No attendance has been recorded in this session yet.</p>
}
