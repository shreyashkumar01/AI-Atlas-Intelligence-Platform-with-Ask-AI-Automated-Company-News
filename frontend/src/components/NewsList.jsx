import React, { useState, useEffect } from 'react';
import { api } from '../api';

export default function NewsList({ companySlug }) {
  const [articles, setArticles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);

  const loadArticles = async () => {
    try {
      setError(null);
      const data = await api.getCompanyNews(companySlug);
      setArticles(data);
    } catch (err) {
      setError(err.message || 'Failed to fetch background intelligence stream.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadArticles();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companySlug]);

  const handleManualSync = async () => {
    try {
      setError(null);
      setRefreshing(true);
      await api.refreshCompanyNews(companySlug);
      const data = await api.getCompanyNews(companySlug);
      setArticles(data);
    } catch (err) {
      setError(err.message || 'On-demand news synchronization failed.');
    } finally {
      setRefreshing(false);
    }
  };

  if (loading) {
    return <div className="loading-state">Querying intelligence archive...</div>;
  }

  return (
    <div className="news-container">
      <div className="tab-header-actions">
        <h3 className="section-title">Automated Intelligence Feed</h3>
        <button
          onClick={handleManualSync}
          disabled={refreshing}
          className="btn-secondary text-xs"
        >
          {refreshing ? "Synchronizing Context..." : "Trigger Live Sync"}
        </button>
      </div>

      {error && (
        <div className="error-banner">
          <p className="error-text">⚠️ {error}</p>
        </div>
      )}

      {articles.length === 0 ? (
        <div className="empty-state-card">
          <p className="empty-title">No recent news found</p>
          <p className="empty-subtitle">No matching industry news markers discovered for this company profile.</p>
        </div>
      ) : (
        <div className="news-grid">
          {articles.map((item) => (
            <div key={item.id} className="news-card">
              <div className="news-meta">
                <span className="news-source">{item.source || 'Unknown source'}</span>
                <span className="news-date">
                  {item.published_at ? new Date(item.published_at).toLocaleDateString() : 'Date unknown'}
                </span>
              </div>
              <h4 className="news-headline">{item.headline}</h4>
              <p className="news-summary">{item.summary}</p>
              <a
                href={item.url}
                target="_blank"
                rel="noreferrer"
                className="news-link-anchor"
              >
                View Article Source ↗
              </a>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
