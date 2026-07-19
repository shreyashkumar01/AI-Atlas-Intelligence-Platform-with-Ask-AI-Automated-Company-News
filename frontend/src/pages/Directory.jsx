import React, { useEffect, useState } from 'react'
import { api } from '../api'
import Filters from '../components/Filters'
import CompanyCard from '../components/CompanyCard'

export default function Directory() {
  const [segment, setSegment] = useState('')
  const [type, setType] = useState('')
  const [q, setQ] = useState('')
  const [result, setResult] = useState({ items: [], total: 0 })
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    const handle = setTimeout(() => {
      setLoading(true)
      api.listCompanies({ segment, type, q })
        .then(setResult)
        .catch((e) => console.error(e))
        .finally(() => setLoading(false))
    }, 250) // debounce
    return () => clearTimeout(handle)
  }, [segment, type, q])

  return (
    <div>
      <h2>Company Directory</h2>
      <Filters segment={segment} setSegment={setSegment} type={type} setType={setType} q={q} setQ={setQ} />
      {loading ? (
        <p>Loading...</p>
      ) : (
        <>
          <p style={{ color: 'var(--muted)' }}>{result.total} companies</p>
          <div className="company-grid">
            {result.items.map((c) => <CompanyCard key={c.slug} company={c} />)}
          </div>
        </>
      )}
    </div>
  )
}
