import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, Camera, CameraOff, RotateCcw, ShieldCheck } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ErrorMessage from '../components/common/ErrorMessage'
import Loading from '../components/common/Loading'
import { useAuth } from '../context/AuthContext'
import { deactivateFaceEnrollment, detectFaceFrame, enrollFace, getFaceEnrollments, getFaceStatus } from '../services/faceService'
import { getStudentById } from '../services/studentService'

const DETECTION_INTERVAL_MS = 800
const MAX_PREVIEW_WIDTH = 640
const REQUIRED_STABLE_FRAMES = 3

function boxIou(first, second) {
  if (!first || !second) return 0
  const overlapWidth = Math.max(0, Math.min(first[2], second[2]) - Math.max(first[0], second[0]))
  const overlapHeight = Math.max(0, Math.min(first[3], second[3]) - Math.max(first[1], second[1]))
  const intersection = overlapWidth * overlapHeight
  const firstArea = Math.max(0, first[2] - first[0]) * Math.max(0, first[3] - first[1])
  const secondArea = Math.max(0, second[2] - second[0]) * Math.max(0, second[3] - second[1])
  return intersection / Math.max(1, firstArea + secondArea - intersection)
}

export default function FaceEnrollment() {
  const { studentId } = useParams()
  const { user } = useAuth()
  const videoRef = useRef(null)
  const cameraFrameRef = useRef(null)
  const overlayRef = useRef(null)
  const streamRef = useRef(null)
  const detectionTimerRef = useRef(null)
  const detectionControllerRef = useRef(null)
  const detectionLoopRef = useRef(null)
  const cameraRunningRef = useRef(false)
  const stableDetectionRef = useRef({ count: 0, box: null })
  const captureStartedRef = useRef(false)

  const [student, setStudent] = useState(null)
  const [status, setStatus] = useState(null)
  const [enrollments, setEnrollments] = useState([])
  const [cameraError, setCameraError] = useState('')
  const [cameraOn, setCameraOn] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [image, setImage] = useState(null)
  const [preview, setPreview] = useState('')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [detectedFaces, setDetectedFaces] = useState([])
  const [detectionStatus, setDetectionStatus] = useState('idle')
  const [detectionImageSize, setDetectionImageSize] = useState(null)
  const [stableFaceCount, setStableFaceCount] = useState(0)

  const stopCamera = useCallback(() => {
    cameraRunningRef.current = false
    if (detectionTimerRef.current) clearTimeout(detectionTimerRef.current)
    detectionTimerRef.current = null
    detectionControllerRef.current?.abort()
    detectionControllerRef.current = null
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    setCameraOn(false)
    setDetectedFaces([])
    setDetectionImageSize(null)
    setDetectionStatus('idle')
    stableDetectionRef.current = { count: 0, box: null }
    setStableFaceCount(0)
  }, [])

  const captureCurrentFrame = useCallback(() => {
    const video = videoRef.current
    if (!video?.videoWidth || captureStartedRef.current) return
    captureStartedRef.current = true
    if (detectionTimerRef.current) clearTimeout(detectionTimerRef.current)
    detectionTimerRef.current = null
    const captureCanvas = document.createElement('canvas')
    captureCanvas.width = video.videoWidth
    captureCanvas.height = video.videoHeight
    captureCanvas.getContext('2d').drawImage(video, 0, 0)
    captureCanvas.toBlob((blob) => {
      if (!blob) {
        captureStartedRef.current = false
        setCameraError('Automatic capture failed. Please retake the image.')
        if (cameraRunningRef.current) {
          detectionTimerRef.current = setTimeout(() => detectionLoopRef.current?.(), DETECTION_INTERVAL_MS)
        }
        return
      }
      setImage(blob)
      setPreview(URL.createObjectURL(blob))
      stopCamera()
    }, 'image/jpeg', 0.9)
  }, [stopCamera])

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [studentData, faceStatus, rows] = await Promise.all([
        getStudentById(studentId), getFaceStatus(studentId), getFaceEnrollments(studentId),
      ])
      setStudent(studentData)
      setStatus(faceStatus)
      setEnrollments(rows)
    } catch (requestError) {
      setError(requestError.userMessage || 'Enrollment status could not be loaded.')
    } finally {
      setLoading(false)
    }
  }, [studentId])

  useEffect(() => {
    load()
    return () => {
      cameraRunningRef.current = false
      if (detectionTimerRef.current) clearTimeout(detectionTimerRef.current)
      detectionControllerRef.current?.abort()
      streamRef.current?.getTracks().forEach((track) => track.stop())
    }
  }, [load])

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  const drawOverlay = useCallback(() => {
    const frame = cameraFrameRef.current
    const canvas = overlayRef.current
    if (!frame || !canvas) return
    const bounds = frame.getBoundingClientRect()
    if (!bounds.width || !bounds.height) return
    const pixelRatio = window.devicePixelRatio || 1
    canvas.width = Math.round(bounds.width * pixelRatio)
    canvas.height = Math.round(bounds.height * pixelRatio)
    canvas.style.width = `${bounds.width}px`
    canvas.style.height = `${bounds.height}px`
    const context = canvas.getContext('2d')
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0)
    context.clearRect(0, 0, bounds.width, bounds.height)

    const sourceWidth = detectionImageSize?.width || frame.videoWidth
    const sourceHeight = detectionImageSize?.height || frame.videoHeight
    if (!sourceWidth || !sourceHeight) return
    // Match object-fit: contain, including the letterbox offset, so backend
    // image-pixel coordinates stay aligned across camera and container ratios.
    const scale = Math.min(bounds.width / sourceWidth, bounds.height / sourceHeight)
    const offsetX = (bounds.width - sourceWidth * scale) / 2
    const offsetY = (bounds.height - sourceHeight * scale) / 2

    context.lineWidth = 3
    context.strokeStyle = '#21d17d'
    context.fillStyle = '#21d17d'
    detectedFaces.forEach((face) => {
      const [x1, y1, x2, y2] = face.bbox
      const x = offsetX + x1 * scale
      const y = offsetY + y1 * scale
      const width = (x2 - x1) * scale
      const height = (y2 - y1) * scale
      context.strokeRect(x, y, width, height)
      for (const [landmarkX, landmarkY] of face.landmarks || []) {
        context.beginPath()
        context.arc(offsetX + landmarkX * scale, offsetY + landmarkY * scale, 3.5, 0, Math.PI * 2)
        context.fill()
      }
    })
  }, [detectedFaces, detectionImageSize])

  useEffect(() => {
    drawOverlay()
    if (!cameraFrameRef.current) return undefined
    const observer = new ResizeObserver(drawOverlay)
    observer.observe(cameraFrameRef.current)
    window.addEventListener('resize', drawOverlay)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', drawOverlay)
    }
  }, [drawOverlay, cameraOn, preview])

  const processDetection = useCallback(async () => {
    if (!cameraRunningRef.current || !videoRef.current) return
    const video = videoRef.current
    if (video.readyState < 2 || !video.videoWidth) {
      detectionTimerRef.current = setTimeout(() => detectionLoopRef.current?.(), 200)
      return
    }
    const scale = Math.min(1, MAX_PREVIEW_WIDTH / video.videoWidth)
    const frameCanvas = document.createElement('canvas')
    frameCanvas.width = Math.max(1, Math.round(video.videoWidth * scale))
    frameCanvas.height = Math.max(1, Math.round(video.videoHeight * scale))
    frameCanvas.getContext('2d').drawImage(video, 0, 0, frameCanvas.width, frameCanvas.height)
    setDetectionStatus('detecting')
    try {
      const frameBlob = await new Promise((resolve) => frameCanvas.toBlob(resolve, 'image/jpeg', 0.65))
      if (!frameBlob) throw new Error('Could not capture a frame for face detection.')
      const controller = new AbortController()
      detectionControllerRef.current = controller
      const result = await detectFaceFrame(frameBlob, controller.signal)
      if (!cameraRunningRef.current) return
      setDetectionImageSize({ width: result.image_width, height: result.image_height })
      setDetectedFaces(result.faces || [])
      const count = result.faces?.length || 0
      setDetectionStatus(count > 1 ? 'multiple' : count === 1 ? 'detected' : 'none')
      setCameraError('')
      if (count === 1 && !captureStartedRef.current) {
        const faceBox = result.faces[0].bbox
        const previous = stableDetectionRef.current
        const stableCount = boxIou(previous.box, faceBox) >= 0.45 ? previous.count + 1 : 1
        stableDetectionRef.current = { count: stableCount, box: faceBox }
        setStableFaceCount(stableCount)
        if (stableCount >= REQUIRED_STABLE_FRAMES) captureCurrentFrame()
      } else {
        stableDetectionRef.current = { count: 0, box: null }
        setStableFaceCount(0)
      }
    } catch (requestError) {
      if (requestError.code !== 'ERR_CANCELED' && requestError.name !== 'CanceledError') {
        setDetectionStatus('error')
        setCameraError(requestError.userMessage || 'Face detection request failed.')
      }
    } finally {
      detectionControllerRef.current = null
      if (cameraRunningRef.current && !captureStartedRef.current) {
        const delay = detectionStatus === 'error' ? 1800 : DETECTION_INTERVAL_MS
        detectionTimerRef.current = setTimeout(() => detectionLoopRef.current?.(), delay)
      }
    }
  }, [captureCurrentFrame, detectionStatus])

  useEffect(() => { detectionLoopRef.current = processDetection }, [processDetection])

  const startCamera = async () => {
    setCameraError('')
    setError('')
    captureStartedRef.current = false
    stableDetectionRef.current = { count: 0, box: null }
    setStableFaceCount(0)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 960 }, height: { ideal: 540 } }, audio: false,
      })
      streamRef.current = stream
      cameraRunningRef.current = true
      setCameraOn(true)
      const video = videoRef.current
      if (video) {
        video.srcObject = stream
        await video.play()
      }
      detectionTimerRef.current = setTimeout(() => detectionLoopRef.current?.(), 150)
    } catch (cameraException) {
      stopCamera()
      setCameraError(cameraException.name === 'NotAllowedError'
        ? 'Camera permission was denied. Allow camera access in your browser settings.'
        : 'Camera is unavailable. Check that it is connected and not in use.')
    }
  }

  const retake = () => {
    setImage(null)
    setPreview('')
    setSuccess('')
    captureStartedRef.current = false
    stableDetectionRef.current = { count: 0, box: null }
    setStableFaceCount(0)
    startCamera()
  }

  const submit = async () => {
    if (!image) return
    setBusy(true)
    setError('')
    setSuccess('')
    try {
      await enrollFace(studentId, image, consent)
      setSuccess('Face enrollment successful. The encrypted embedding has been stored.')
      setImage(null)
      setPreview('')
      setConsent(false)
      await load()
    } catch (requestError) {
      setError(requestError.userMessage || 'Face enrollment failed. Try another image.')
    } finally {
      setBusy(false)
    }
  }

  const deactivate = async (row) => {
    if (!window.confirm('Deactivate this face enrollment? It will no longer be available for recognition.')) return
    try {
      await deactivateFaceEnrollment(studentId, row.id)
      await load()
    } catch (requestError) {
      setError(requestError.userMessage || 'Enrollment could not be deactivated.')
    }
  }

  if (loading) return <Loading label="Loading face enrollment" />
  if (!student) return <ErrorMessage message={error || 'Student not found.'} onRetry={load} />

  const detectionLabel = {
    idle: 'Detection is ready when the camera starts',
    detecting: 'Checking live frame…',
    detected: `Face detected · hold still (${stableFaceCount}/${REQUIRED_STABLE_FRAMES})`,
    none: 'No face detected',
    multiple: `Multiple faces detected (${detectedFaces.length})`,
    error: 'Face detection unavailable',
  }[detectionStatus]

  return <>
    <PageHeader eyebrow="BIOMETRIC ENROLLMENT" title="Face enrollment"
      description={`${student.first_name} ${student.last_name} · ${student.student_code}`}
      action={<Link className="button button-secondary" to={`/students/${student.id}`}><ArrowLeft size={15} /> Student profile</Link>} />
    {error && <ErrorMessage message={error} />}
    {success && <div className="success-message" role="status"><ShieldCheck size={17} />{success}</div>}
    {cameraError && <ErrorMessage message={cameraError} />}
    <div className="face-layout">
      <section className="panel face-capture">
        <div className="panel-heading">
          <div><div className="eyebrow">CAMERA CAPTURE</div><h2>Automatic face capture</h2></div>
          <Camera size={18} color="#8090a5" />
        </div>
        <div className="camera-frame" ref={cameraFrameRef}>
          {preview
            ? <img src={preview} alt="Captured face preview" />
            : <video ref={videoRef} autoPlay playsInline muted aria-label="Live camera preview" />}
          <canvas ref={overlayRef} className="face-detection-overlay" aria-hidden="true" />
          {!preview && !cameraOn && <div className="camera-empty"><CameraOff size={28} /><span>Camera is off</span></div>}
        </div>
        <div className={`face-detection-status detection-${detectionStatus}`} role="status">
          <span className="detection-indicator" />{detectionLabel}
          {detectedFaces.length > 0 && detectionStatus !== 'idle' && <small>{detectedFaces.length} face{detectedFaces.length === 1 ? '' : 's'} · Keras + ONNX</small>}
        </div>
        <div className="camera-actions">
          {!image ? (cameraOn
            ? <button className="button button-secondary" onClick={stopCamera}><CameraOff size={15} /> Stop camera</button>
            : <button className="button button-primary" onClick={startCamera}><Camera size={15} /> Start camera</button>)
            : <>
              <button className="button button-secondary" onClick={retake}><RotateCcw size={15} /> Retake</button>
              <button className="button button-primary" disabled={!consent || busy} onClick={submit}>
                {busy ? 'Checking and saving…' : 'Save enrollment'}
              </button>
            </>}
        </div>
        <label className="consent-line">
          <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
          <span>I confirm that the student or authorized guardian has agreed to biometric enrollment and its use for attendance.</span>
        </label>
        <p className="form-hint">Keep one face in view and hold still. A preview is captured automatically after three steady detections; review it, then save or retake. Only the encrypted face embedding is stored.</p>
      </section>
      <section className="panel">
        <div className="panel-heading">
          <div><div className="eyebrow">ENROLLMENT RECORD</div><h2>Current status</h2></div>
          <span className={`status-badge ${status?.compatible_count ? 'status-active' : 'status-archived'}`}>
            {status?.compatible_count ? 'Ready for recognition' : 'Needs enrollment'}
          </span>
        </div>
        <p className="face-status-copy">{status?.compatible_count || 0} compatible active enrollment{status?.compatible_count === 1 ? '' : 's'} ({status?.active_count || 0} total active). Embedding values are encrypted in the database and are never returned by the API.</p>
        {status?.active_count > 0 && !status?.compatible_count && <div className="notice-success">The recognition preprocessing version changed. Capture and enroll this student again so live attendance can use a compatible embedding.</div>}
        <div className="enrollment-list">
          {enrollments.map((row) => <div className="enrollment-row" key={row.id}>
            <div><strong>{row.model_version}</strong><small>{new Date(row.created_at).toLocaleString()} · {row.is_active ? 'Active' : 'Inactive'}</small></div>
            {row.is_active && user?.role !== 'operator' && <button className="row-action" onClick={() => deactivate(row)}>Deactivate</button>}
          </div>)}
          {!enrollments.length && <div className="empty-state compact-empty"><h3>No enrollment history</h3><p>Capture a face image to create an enrollment.</p></div>}
        </div>
      </section>
    </div>
  </>
}
