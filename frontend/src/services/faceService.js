import api from './api'

export const getFaceStatus = (studentId) => api.get(`/students/${studentId}/face-enrollment-status`).then((r) => r.data)
export const getFaceEnrollments = (studentId) => api.get(`/students/${studentId}/face-enrollments`).then((r) => r.data)
export const detectFaceFrame = (image, signal) => {
  const body = new FormData(); body.append('file', image, 'face-preview.jpg')
  return api.post('/face/detect', body, { signal, timeout: 10000 }).then((r) => r.data)
}
export const enrollFace = (studentId, image, consentConfirmed) => {
  const body = new FormData(); body.append('file', image, 'face-capture.jpg'); body.append('consent_confirmed', String(consentConfirmed))
  return api.post(`/students/${studentId}/enroll-face/camera`, body, { timeout: 120000, headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data)
}
export const deactivateFaceEnrollment = (studentId, enrollmentId) => api.delete(`/students/${studentId}/face-enrollments/${enrollmentId}`).then((r) => r.data)
