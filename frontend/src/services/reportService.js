import api from './api'

export const getOverview = () => api.get('/reports/overview').then((r) => r.data)
export const getDailyReport = (params = {}) => api.get('/reports/daily', { params }).then((r) => r.data)
export const getMonthlyReport = (params = {}) => api.get('/reports/monthly', { params }).then((r) => r.data)
export const getClassroomReport = (id) => api.get(`/reports/classroom/${id}`).then((r) => r.data)
export const getStudentReport = (id) => api.get(`/reports/student/${id}`).then((r) => r.data)
export const getTrends = (params = {}) => api.get('/reports/trends', { params }).then((r) => r.data)
export const getLowAttendance = (params = {}) => api.get('/reports/low-attendance', { params }).then((r) => r.data)
export const downloadReport = async (format, params = {}) => {
  const response = await api.get(`/reports/export/${format}`, { params, responseType: 'blob' })
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a'); link.href = url; link.download = `facetrack-attendance.${format}`; link.click()
  URL.revokeObjectURL(url)
}
