const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

function authHeader(token) {
  return { Authorization: `Bearer ${token}` }
}

export const api = {
  // --- Public: directory / profile / news ---------------------------------
  listCompanies: (params = {}) => {
    const qs = new URLSearchParams(
      Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v != null))
    )
    return request(`/companies?${qs.toString()}`)
  },
  getCompany: (slug) => request(`/companies/${slug}`),
  getCompanyProblems: (slug) => request(`/companies/${slug}/problems`),
  getCompanyNews: (slug) => request(`/companies/${slug}/news`),
  refreshCompanyNews: (slug) => request(`/companies/${slug}/news/refresh`, { method: 'POST' }),

  // --- Public: Ask AI -------------------------------------------------------
  ask: (question) => request('/ask', { method: 'POST', body: JSON.stringify({ question }) }),

  // --- Admin: auth ----------------------------------------------------------
  adminLogin: (password) =>
    request('/admin/login', { method: 'POST', body: JSON.stringify({ password }) }),

  // --- Admin: discovery -------------------------------------------------
  discover: (sector, country, token) =>
    request('/admin/discover', {
      method: 'POST',
      body: JSON.stringify({ sector, country }),
      headers: authHeader(token),
    }),
  getDiscoveryCandidates: (token, status) =>
    request(`/admin/discovery-candidates${status ? `?status=${status}` : ''}`, {
      headers: authHeader(token),
    }),
  editDiscoveryCandidate: (id, editedFields, token) =>
    request(`/admin/discovery-candidates/${id}`, {
      method: 'PUT',
      body: JSON.stringify(editedFields),
      headers: authHeader(token),
    }),
  approveDiscoveryCandidate: (id, token) =>
    request(`/admin/discovery-candidates/${id}/approve`, {
      method: 'POST',
      headers: authHeader(token),
    }),
  rejectDiscoveryCandidate: (id, token) =>
    request(`/admin/discovery-candidates/${id}/reject`, {
      method: 'POST',
      headers: authHeader(token),
    }),

  // --- Admin: manual company management -----------------------------------
  listAllCompanies: (token) => request('/admin/companies', { headers: authHeader(token) }),
  createCompany: (payload, token) =>
    request('/admin/companies', {
      method: 'POST',
      body: JSON.stringify(payload),
      headers: authHeader(token),
    }),
  updateCompany: (id, payload, token) =>
    request(`/admin/companies/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
      headers: authHeader(token),
    }),
}
