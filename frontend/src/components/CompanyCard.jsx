import React from 'react'
import { useNavigate } from 'react-router-dom'

export default function CompanyCard({ company }) {
  const navigate = useNavigate()
  return (
    <div className="company-card" onClick={() => navigate(`/companies/${company.slug}`)}>
      <h4>{company.name}</h4>
      <div className="maturity-badge">
        {company.ai_category || 'AI category unknown'} · Maturity {company.maturity ?? '?'}/5
      </div>
      <div>
        {(company.segment_tags || []).slice(0, 3).map((t) => (
          <span key={t} className="tag">{t}</span>
        ))}
      </div>
    </div>
  )
}
