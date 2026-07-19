import React, { useEffect, useState } from 'react';
import { api } from '../api';
import './Admin.css';

function confidenceTier(score) {
  if (score >= 0.7) return 'high';
  if (score >= 0.4) return 'med';
  return 'low';
}

function EditCandidateModal({ candidate, onClose, onSave }) {
  const [fields, setFields] = useState({
    name: candidate.proposed_fields.name || '',
    website: candidate.proposed_fields.website || '',
    ai_category: candidate.proposed_fields.ai_category || '',
    company_type: candidate.proposed_fields.company_type || '',
    segment_tags: (candidate.proposed_fields.segment_tags || []).join(', '),
    use_cases: (candidate.proposed_fields.use_cases || []).join(', '),
  });
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave({
        ...fields,
        segment_tags: fields.segment_tags.split(',').map(s => s.trim()).filter(Boolean),
        use_cases: fields.use_cases.split(',').map(s => s.trim()).filter(Boolean),
      });
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-content" onClick={(e) => e.stopPropagation()}>
        <h3>Edit candidate before approval</h3>
        <p className="modal-hint">
          Correct anything the extraction step got wrong or left incomplete. This
          only edits the staged candidate -- nothing is written to the directory
          until you approve it.
        </p>
        {[
          ['name', 'Name'],
          ['website', 'Website'],
          ['ai_category', 'AI category'],
          ['company_type', 'Company type'],
          ['segment_tags', 'Segment tags (comma-separated)'],
          ['use_cases', 'Use cases (comma-separated)'],
        ].map(([key, label]) => (
          <label key={key} className="modal-field">
            <span>{label}</span>
            <input
              value={fields[key]}
              onChange={(e) => setFields({ ...fields, [key]: e.target.value })}
            />
          </label>
        ))}
        <div className="modal-actions">
          <button className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
          <button className="btn-primary" onClick={handleSave} disabled={saving}>
            {saving ? 'Saving...' : 'Save changes'}
          </button>
        </div>
      </div>
    </div>
  );
}

function CandidateCard({ candidate, token, onChanged }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(null);
  const tier = confidenceTier(candidate.confidence);
  const duplicateOf = candidate.confidence_breakdown?.duplicate_of_existing_company;

  const handleApprove = async () => {
    setBusy(true);
    setActionError(null);
    try {
      await api.approveDiscoveryCandidate(candidate.id, token);
      await onChanged();
    } catch (err) {
      setActionError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    setBusy(true);
    setActionError(null);
    try {
      await api.rejectDiscoveryCandidate(candidate.id, token);
      await onChanged();
    } catch (err) {
      setActionError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async (editedFields) => {
    await api.editDiscoveryCandidate(candidate.id, editedFields, token);
    await onChanged();
  };

  return (
    <div className="candidate-card">
      <div className="candidate-card-header">
        <h4>{candidate.name}</h4>
        <span className={`confidence-badge confidence-${tier}`}>
          {(candidate.confidence * 100).toFixed(0)}% confidence
        </span>
      </div>

      <div className="confidence-bar-track">
        <div className={`confidence-bar-fill confidence-${tier}`} style={{ width: `${candidate.confidence * 100}%` }} />
      </div>

      <div className="candidate-meta">
        {candidate.proposed_fields.ai_category || 'AI category unknown'} ·{' '}
        {(candidate.proposed_fields.segment_tags || []).join(', ') || 'no segment tags'}
      </div>

      {duplicateOf && (
        <div className="warning-line">⚠ Possible duplicate of existing company: {duplicateOf}</div>
      )}

      <div className="evidence-list">
        <strong>Evidence:</strong>
        {(candidate.evidence || []).map((e, i) => (
          <a key={i} className="evidence-link" href={e.url} target="_blank" rel="noopener noreferrer">
            {e.title || e.url}
          </a>
        ))}
        {(!candidate.evidence || candidate.evidence.length === 0) && (
          <span className="warning-line">No evidence attached — this candidate should have been rejected automatically.</span>
        )}
      </div>

      {actionError && <p className="error-text">⚠️ {actionError}</p>}

      {candidate.status === 'pending' ? (
        <div className="candidate-actions">
          <button className="btn-secondary" onClick={() => setEditing(true)} disabled={busy}>Edit</button>
          <button className="btn-primary" onClick={handleApprove} disabled={busy}>Approve</button>
          <button className="btn-danger" onClick={handleReject} disabled={busy}>Reject</button>
        </div>
      ) : (
        <div className="candidate-status-line">Status: {candidate.status}</div>
      )}

      {editing && (
        <EditCandidateModal
          candidate={candidate}
          onClose={() => setEditing(false)}
          onSave={handleSaveEdit}
        />
      )}
    </div>
  );
}

export default function Admin() {
  const [token, setToken] = useState(localStorage.getItem('admin_token') || '');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState(null);

  const [sector, setSector] = useState('');
  const [country, setCountry] = useState('Germany');
  const [discovering, setDiscovering] = useState(false);
  const [statusLog, setStatusLog] = useState([]);
  const [candidates, setCandidates] = useState([]);
  const [candidateFilter, setCandidateFilter] = useState('');

  const [companies, setCompanies] = useState([]);
  const [manualForm, setManualForm] = useState({ name: '', website: '', ai_category: '', company_type: 'Vendor' });
  const [manualStatus, setManualStatus] = useState(null);
  const [editingCompanyId, setEditingCompanyId] = useState(null);

  const log = (line) => setStatusLog((prev) => [...prev, `${new Date().toLocaleTimeString()} — ${line}`]);

  const loadCandidates = async (tok) => {
    try {
      const data = await api.getDiscoveryCandidates(tok || token, candidateFilter || undefined);
      setCandidates(data);
    } catch (err) {
      log(`Failed to load candidates: ${err.message}`);
    }
  };

  const loadCompanies = async (tok) => {
    try {
      const data = await api.listAllCompanies(tok || token);
      setCompanies(data);
    } catch (err) {
      log(`Failed to load companies: ${err.message}`);
    }
  };

  useEffect(() => {
    if (token) {
      loadCandidates(token);
      loadCompanies(token);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, candidateFilter]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginError(null);
    try {
      const { token: newToken } = await api.adminLogin(password);
      localStorage.setItem('admin_token', newToken);
      setToken(newToken);
    } catch (err) {
      setLoginError(err.message);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem('admin_token');
    setToken('');
  };

  const handleDiscover = async (e) => {
    e.preventDefault();
    setDiscovering(true);
    setStatusLog([]);
    log(`Searching for AI vendors in "${sector}" (${country})...`);
    try {
      const result = await api.discover(sector, country, token);
      log(`Retrieval + grounded extraction + verification complete: ${result.length} candidate(s) passed the evidence gate.`);
      await loadCandidates(token);
    } catch (err) {
      log(`Discovery failed: ${err.message}`);
    } finally {
      setDiscovering(false);
    }
  };

  const handleManualSubmit = async (e) => {
    e.preventDefault();
    setManualStatus(null);
    try {
      if (editingCompanyId) {
        await api.updateCompany(editingCompanyId, manualForm, token);
        setManualStatus('Company updated and re-indexed — Ask AI reflects the change immediately.');
      } else {
        await api.createCompany(manualForm, token);
        setManualStatus('Company added and indexed — check the directory.');
      }
      setManualForm({ name: '', website: '', ai_category: '', company_type: 'Vendor' });
      setEditingCompanyId(null);
      await loadCompanies(token);
    } catch (err) {
      setManualStatus(`Error: ${err.message}`);
    }
  };

  const startEditingCompany = (company) => {
    setEditingCompanyId(company.id);
    setManualForm({
      name: company.name,
      website: company.website || '',
      ai_category: company.ai_category || '',
      company_type: company.company_type || 'Vendor',
    });
    window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
  };

  if (!token) {
    return (
      <div className="admin-login-page">
        <h2>Admin Login</h2>
        <form onSubmit={handleLogin} className="admin-login-form">
          <input
            type="password"
            placeholder="Admin password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <button className="btn-primary" type="submit">Log in</button>
        </form>
        {loginError && <p className="error-text">⚠️ {loginError}</p>}
      </div>
    );
  }

  return (
    <div className="admin-page">
      <div className="admin-page-header">
        <h2>Admin Dashboard</h2>
        <button className="btn-secondary" onClick={handleLogout}>Log out</button>
      </div>

      <section className="admin-section">
        <h3>AI-Powered Company Discovery</h3>
        <form onSubmit={handleDiscover} className="discovery-form">
          <input
            placeholder="Sector (e.g. Dairy Processing)"
            value={sector}
            onChange={(e) => setSector(e.target.value)}
          />
          <input
            placeholder="Country"
            value={country}
            onChange={(e) => setCountry(e.target.value)}
          />
          <button className="btn-primary" type="submit" disabled={discovering || !sector}>
            {discovering ? 'Searching...' : 'Run discovery'}
          </button>
        </form>

        {statusLog.length > 0 && (
          <div className="status-log">
            {statusLog.map((line, i) => <div key={i} className="status-log-line">{line}</div>)}
          </div>
        )}

        <div className="candidate-filter-row">
          <label>Filter:</label>
          <select value={candidateFilter} onChange={(e) => setCandidateFilter(e.target.value)}>
            <option value="">All</option>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>

        {candidates.length === 0 ? (
          <div className="empty-state-card">
            <p className="empty-title">No candidates yet</p>
            <p className="empty-subtitle">Run a discovery above, or none passed the evidence/verification gate.</p>
          </div>
        ) : (
          candidates.map((c) => (
            <CandidateCard key={c.id} candidate={c} token={token} onChanged={() => loadCandidates(token)} />
          ))
        )}
      </section>

      <section className="admin-section">
        <h3>{editingCompanyId ? 'Edit Company' : 'Manual: Add Company'}</h3>
        <form onSubmit={handleManualSubmit} className="manual-form">
          <input
            placeholder="Name"
            value={manualForm.name}
            onChange={(e) => setManualForm({ ...manualForm, name: e.target.value })}
            required
          />
          <input
            placeholder="Website"
            value={manualForm.website}
            onChange={(e) => setManualForm({ ...manualForm, website: e.target.value })}
          />
          <input
            placeholder="AI category"
            value={manualForm.ai_category}
            onChange={(e) => setManualForm({ ...manualForm, ai_category: e.target.value })}
          />
          <div className="manual-form-actions">
            <button className="btn-primary" type="submit">
              {editingCompanyId ? 'Save changes' : 'Add company'}
            </button>
            {editingCompanyId && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => { setEditingCompanyId(null); setManualForm({ name: '', website: '', ai_category: '', company_type: 'Vendor' }); }}
              >
                Cancel edit
              </button>
            )}
          </div>
        </form>
        {manualStatus && <p className="status-note">{manualStatus}</p>}
      </section>

      <section className="admin-section">
        <h3>All Companies ({companies.length})</h3>
        <table className="companies-table">
          <thead>
            <tr>
              <th>Name</th><th>Type</th><th>Source</th><th>Status</th><th></th>
            </tr>
          </thead>
          <tbody>
            {companies.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>{c.company_type || '—'}</td>
                <td>{c.source}</td>
                <td>{c.status}</td>
                <td><button className="btn-secondary" onClick={() => startEditingCompany(c)}>Edit</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
