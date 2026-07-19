import React from 'react'

const COMPANY_TYPES = ['Vendor', 'Startup', 'Internal / In-house']

export default function Filters({ segment, setSegment, type, setType, q, setQ }) {
  return (
    <div className="filters">
      <input
        placeholder="Search companies or use cases..."
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <input
        placeholder="Segment (e.g. Packaging & Bottling)"
        value={segment}
        onChange={(e) => setSegment(e.target.value)}
      />
      <select value={type} onChange={(e) => setType(e.target.value)}>
        <option value="">All company types</option>
        {COMPANY_TYPES.map((t) => (
          <option key={t} value={t}>{t}</option>
        ))}
      </select>
    </div>
  )
}
