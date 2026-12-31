import api from './api'

export const listAttendanceSessions = (params = {}) => api.get('/attendance-sessions', { params }).then((r) => r.data)
export const getAttendanceSession = (id) => api.get(`/attendance-sessions/${id}`).then((r) => r.data)
export const createAttendanceSession = (payload) => api.post('/attendance-sessions', payload).then((r) => r.data)
export const updateAttendanceSession = (id, payload) => api.put(`/attendance-sessions/${id}`, payload).then((r) => r.data)
export const startAttendanceSession = (id) => api.patch(`/attendance-sessions/${id}/start`).then((r) => r.data)
export const completeAttendanceSession = (id) => api.patch(`/attendance-sessions/${id}/complete`).then((r) => r.data)
export const cancelAttendanceSession = (id) => api.patch(`/attendance-sessions/${id}/cancel`).then((r) => r.data)
export const getAttendanceSummary = (id) => api.get(`/attendance-sessions/${id}/summary`).then((r) => r.data)
export const listClassroomSessions = (id, params = {}) => api.get(`/classrooms/${id}/attendance-sessions`, { params }).then((r) => r.data)
