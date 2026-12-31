import api from './api'

export const listAttendance = (params = {}) => api.get('/attendance', { params }).then((r) => r.data)
export const getAttendance = (id) => api.get(`/attendance/${id}`).then((r) => r.data)
export const getAttendanceAudit = (id) => api.get(`/attendance/${id}/audit`).then((r) => r.data)
export const createManualAttendance = (payload) => api.post('/attendance/manual', payload).then((r) => r.data)
export const updateAttendance = (id, payload) => api.put(`/attendance/${id}`, payload).then((r) => r.data)
export const updateAttendanceStatus = (id, status, reason) => api.patch(`/attendance/${id}/status`, { status, reason }).then((r) => r.data)
export const getAttendanceHistory = (studentId, params = {}) => api.get(`/students/${studentId}/attendance-history`, { params }).then((r) => r.data)
export const getUnmarkedStudents = (sessionId) => api.get(`/attendance-sessions/${sessionId}/unmarked-students`).then((r) => r.data)
export const finalizeSession = (sessionId) => api.post(`/attendance-sessions/${sessionId}/finalize`, { confirm_absent: true }).then((r) => r.data)
