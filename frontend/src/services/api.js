import axios from 'axios'

const api = axios.create({
  // Use the Vite same-origin proxy by default so the browser does not need to
  // resolve a machine-local backend hostname (common in forwarded previews).
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  withCredentials: true,
  timeout: 15000,
  headers: { Accept: 'application/json' },
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && typeof window !== 'undefined') {
      window.dispatchEvent(new Event('facetrack:unauthorized'))
    }
    const detail = error.response?.data?.detail
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg).join(', ')
      : typeof detail === 'string' ? detail : error.message || 'The request could not be completed.'
    return Promise.reject(Object.assign(error, { userMessage: message }))
  },
)

export default api
