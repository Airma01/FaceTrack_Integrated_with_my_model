import api from './api'

export const recognizeFrame = (sessionId, blob, signal) => {
  const data = new FormData()
  data.append('file', blob, 'attendance-frame.jpg')
  return api.post(`/attendance-sessions/${sessionId}/recognize`, data, { signal, timeout: 30000 }).then((r) => r.data)
}
export const getLiveResults = (sessionId) => api.get(`/attendance-sessions/${sessionId}/live-results`).then((r) => r.data)
export const getRecognitionStatistics = (sessionId) => api.get(`/attendance-sessions/${sessionId}/recognition-statistics`).then((r) => r.data)
