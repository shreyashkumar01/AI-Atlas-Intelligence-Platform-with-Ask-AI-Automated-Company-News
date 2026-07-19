import React, { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../api'
import NewsList from '../components/NewsList'

const TABS = ['Overview', 'Problems Solved', 'Newsletter']

export default function CompanyProfile() {
  const { slug } = useParams()
  const [company, setCompany] = useState(null)
  const [problems, setProblems] = useState([])
  const [tab, setTab] = useState('Overview')
  const [error, setError] = useState(null)

  useEffect(() => {
    setError(null)
    setCompany(null)
    api.getCompany(slug).then(setCompany).catch((e) => setError(e.message))
    api.getCompanyProblems(slug).then(setProblems).catch(() => {})
    // News is intentionally NOT fetched here -- NewsList self-fetches from
    // `companySlug` (and handles its own refresh/loading/error state), so
    // there's a single source of truth for news data instead of two.
  }, [slug])

  if (error) return <div className="empty-state">{error}</div>
  if (!company) return <p>Loading...</p>

  return (
    <div>
      <div className="profile-header">
        <div>
          <h2 style={{ margin: 0 }}>{company.name}</h2>
          <div style={{ color: 'var(--muted)' }}>
            {company.ai_category} · {company.company_type}
            {company.website && (
              <> · <a href={company.website} target="_blank" rel="noopener noreferrer">{company.website}</a></>
            )}
          </div>
        </div>
      </div>

      <div className="tabs">
        {TABS.map((t) => (
          <div key={t} className={`tab ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}
          </div>
        ))}
      </div>

      {tab === 'Overview' && (
        <div>
          <Field label="Segment tags" value={(company.segment_tags || []).join(', ')} />
          <Field label="Use cases" value={(company.use_cases || []).join(', ')} />
          <Field label="Top German customers" value={(company.top_german_customers || []).join(', ')} />
          <Field label="Funding" value={company.funding} />
          <Field label="Estimated revenue" value={company.estimated_revenue} />
          <Field label="Maturity" value={`${company.maturity ?? '?'}/5`} />
          <Field label="Deployment evidence" value={company.deployment_evidence} />
          <Field label="Source" value={company.source} />
        </div>
      )}

      {tab === 'Problems Solved' && (
        <div>
          {problems.length === 0 ? (
            <div className="empty-state">No mapped problems found for this company.</div>
          ) : (
            problems.map((p) => (
              <div key={p.id} className="news-item">
                <strong>{p.category}</strong> {p.rank && <span className="tag">rank #{p.rank}</span>}
                <p style={{ margin: '6px 0' }}>{p.ai_solution_use_case}</p>
                <div style={{ fontSize: 13, color: 'var(--muted)' }}>
                  Severity {p.severity}/5 · ROI: {p.roi_benchmark || 'n/a'} · Payback: {p.payback_period || 'n/a'}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === 'Newsletter' && <NewsList companySlug={slug} />}
    </div>
  )
}

function Field({ label, value }) {
  return (
    <div className="field-row">
      <div className="field-label">{label}</div>
      <div>{value || '—'}</div>
    </div>
  )
}
