import React, { useState, useRef, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { Send, Bot, User, Loader } from 'lucide-react';

export default function AskAI() {
  const [question, setQuestion] = useState('');
  const [history, setHistory] = useState([
    {
      type: 'assistant',
      text: "Hello! I am AI Atlas, your evidence-grounded market intelligence assistant. Ask me anything about the companies, sectors, or industry problems in my knowledge base.",
      sources: []
    }
  ]);
  const [loading, setLoading] = useState(false);
  const chatBottomRef = useRef(null);

  useEffect(() => {
    chatBottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [history, loading]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!question.trim() || loading) return;

    const currentQuestion = question.trim();
    setQuestion('');
    setHistory(prev => [...prev, { type: 'user', text: currentQuestion }]);
    setLoading(true);

    try {
      const data = await api.ask(currentQuestion);
      setHistory(prev => [...prev, {
        type: 'assistant',
        text: data.answer,
        sources: data.sources || []
      }]);
    } catch (err) {
      console.error(err);
      setHistory(prev => [...prev, {
        type: 'assistant',
        text: "Apologies, I encountered an issue querying the knowledge base. Please try again.",
        sources: []
      }]);
    } finally {
      setLoading(false);
    }
  };

  // NOTE: source.url_or_slug is already the bare slug for company citations
  // (see backend services/ask_service.py::_title_for) -- it is never a path
  // like "/companies/xyz", so no string surgery is needed here. Doing a
  // .replace('/companies/', '') on it was a no-op that masked an incorrect
  // assumption about the API shape; removed for both renderers below.
  const renderTextWithCitations = (text, sources) => {
    if (!text) return null;
    const parts = text.split(/(\[S\d+\])/g);

    return parts.map((part, idx) => {
      const match = part.match(/\[S(\d+)\]/);
      if (match) {
        const source = sources.find(s => s.marker === part);
        if (source) {
          if (source.source_type === 'company') {
            return (
              <Link key={idx} to={`/companies/${source.url_or_slug}`} className="citation-link" title={source.title}>
                {part}
              </Link>
            );
          } else if (source.source_type === 'news') {
            return (
              <a key={idx} href={source.url_or_slug} target="_blank" rel="noopener noreferrer" className="citation-link" title={source.title}>
                {part}
              </a>
            );
          } else {
            return (
              <span key={idx} className="citation-link" title={source.title}>
                {part}
              </span>
            );
          }
        }
      }
      return part;
    });
  };

  return (
    <div className="ask-sidebar">
      <div className="ask-sidebar-header">
        <Bot size={20} className="text-primary" />
        <h2>Ask AI Assistant</h2>
      </div>

      <div className="ask-chat-history">
        {history.map((msg, i) => (
          <div key={i} className={`chat-bubble ${msg.type}`}>
            <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.35rem', alignItems: 'center' }}>
              {msg.type === 'user' ? (
                <>
                  <User size={14} className="text-muted" />
                  <strong style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>You</strong>
                </>
              ) : (
                <>
                  <Bot size={14} className="text-primary" />
                  <strong style={{ fontSize: '0.75rem', color: 'var(--primary-hover)' }}>AI Atlas</strong>
                </>
              )}
            </div>

            <div style={{ wordBreak: 'break-word' }}>
              {msg.type === 'assistant'
                ? renderTextWithCitations(msg.text, msg.sources)
                : msg.text}
            </div>

            {msg.type === 'assistant' && msg.sources && msg.sources.length > 0 && (
              <div className="sources-box">
                <div className="sources-title">Sources & Citations:</div>
                {msg.sources.map((src, sIdx) => {
                  const isCompany = src.source_type === 'company';
                  const isNews = src.source_type === 'news';

                  if (isCompany) {
                    return (
                      <Link key={sIdx} to={`/companies/${src.url_or_slug}`} className="source-item-link">
                        {src.marker} {src.title} (Directory Profile)
                      </Link>
                    );
                  } else if (isNews) {
                    return (
                      <a key={sIdx} href={src.url_or_slug} target="_blank" rel="noopener noreferrer" className="source-item-link">
                        {src.marker} {src.title} (External Article)
                      </a>
                    );
                  } else {
                    return (
                      <div key={sIdx} style={{ color: 'var(--text-muted)', marginBottom: '0.25rem' }}>
                        {src.marker} {src.title}
                      </div>
                    );
                  }
                })}
              </div>
            )}
          </div>
        ))}
        {loading && (
          <div className="chat-bubble assistant" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Loader size={16} className="spinner" />
            <span>Consulting intelligence index...</span>
          </div>
        )}
        <div ref={chatBottomRef} />
      </div>

      <form onSubmit={handleSubmit} className="ask-input-form">
        <input
          type="text"
          value={question}
          onChange={e => setQuestion(e.target.value)}
          placeholder="Ask a question about vendors..."
          className="ask-input"
          disabled={loading}
        />
        <button type="submit" className="ask-send-btn" disabled={loading || !question.trim()}>
          <Send size={16} />
        </button>
      </form>
    </div>
  );
}
