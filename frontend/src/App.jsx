import React from 'react'
import { Routes, Route, NavLink } from 'react-router-dom'
import Directory from './pages/Directory.jsx'
import CompanyProfile from './pages/CompanyProfile.jsx'
import Admin from './pages/Admin.jsx'
import AskAI from './components/AskAI.jsx'

export default function App() {
  return (
    <div className="app-shell">
      <header className="topbar">
        <strong>AI Atlas</strong>
        <nav>
          <NavLink to="/" end className={({ isActive }) => (isActive ? 'active' : '')}>Directory</NavLink>
          <NavLink to="/admin" className={({ isActive }) => (isActive ? 'active' : '')}>Admin</NavLink>
        </nav>
      </header>

      <div className="main-content">
        <div className="page-body">
          <Routes>
            <Route path="/" element={<Directory />} />
            <Route path="/companies/:slug" element={<CompanyProfile />} />
            <Route path="/admin" element={<Admin />} />
          </Routes>
        </div>

        {/* Ask AI is rendered once, here, so it's a persistent panel visible
            across the directory, every company profile, AND the admin page --
            not just on one route. This is what makes it "prominent... not a
            buried tab" and keeps navigation between profiles and Ask AI
            seamless, per the brief. */}
        <aside className="ask-ai-panel">
          <AskAI />
        </aside>
      </div>
    </div>
  )
}
