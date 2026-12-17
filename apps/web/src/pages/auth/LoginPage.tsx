import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Lock, Shield } from 'lucide-react'
import { useAuth } from '../../auth/AuthContext'
import { WatermarkFooter } from '../../components/WatermarkFooter'
import { ApiError } from '../../api/client'

const DEMO_ACCOUNTS = [
  { label: 'Admin', email: 'admin@peopleos.io', desc: 'Full governance, audit & encryption' },
  { label: 'HR', email: 'hr@peopleos.io', desc: 'Lifecycle, policies & GDPR' },
  { label: 'Manager', email: 'manager@peopleos.io', desc: 'Least-privilege: Core Platform reports only' },
  { label: 'Employee', email: 'employee@peopleos.io', desc: 'Public directory + own encrypted PII' },
  { label: 'Candidate', email: 'candidate@peopleos.io', desc: 'Self profile & own documents only' },
]

export function LoginPage() {
  const { login, register } = useAuth()
  const navigate = useNavigate()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('admin@peopleos.io')
  const [password, setPassword] = useState('Password123!')
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      if (mode === 'login') {
        await login(email, password)
      } else {
        await register({ email, password, first_name: firstName, last_name: lastName })
      }
      navigate('/people')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-[#F8F9FB] flex flex-col justify-center py-12 px-4 sm:px-6">
      <div className="max-w-4xl w-full mx-auto grid grid-cols-1 md:grid-cols-12 gap-8 items-start">
        <div className="md:col-span-5 space-y-5 pt-2">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#1E40AF] text-white flex items-center justify-center font-bold text-lg">
              P
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">PeopleOS</h1>
              <p className="text-xs text-slate-500">Unified HR & Privacy-First People Platform</p>
            </div>
          </div>

          <p className="text-sm text-slate-600 leading-relaxed">
            One unified <span className="font-medium text-slate-900">Person</span> record moving cleanly from{' '}
            <span className="font-medium text-slate-900">Candidate → Employee → Alumni</span>, backed by field-level
            AES-256-GCM encryption, least-privilege access, and an immutable hash-chained audit trail.
          </p>

          <div className="card-surface p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 uppercase tracking-wider">
              <Shield className="w-3.5 h-3.5 text-[#1E40AF]" />
              Quick Role Demo Switcher
            </div>
            <p className="text-xs text-slate-500">
              Select a seeded persona to verify role-based scoping (password: <code className="text-slate-700">Password123!</code>):
            </p>
            <div className="space-y-1.5 pt-1">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  id={`demo-role-${acc.label.toLowerCase()}`}
                  type="button"
                  onClick={() => {
                    setMode('login')
                    setEmail(acc.email)
                    setPassword('Password123!')
                    setError(null)
                  }}
                  className={`w-full text-left px-3 py-2 rounded-lg border text-xs transition-colors cursor-pointer ${
                    email === acc.email && mode === 'login'
                      ? 'bg-[#EFF4FF] border-[#BFDBFE] text-slate-900'
                      : 'bg-white border-slate-200 hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between font-semibold">
                    <span>{acc.label}</span>
                    <span className="font-mono text-[11px] font-normal text-slate-500">{acc.email}</span>
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">{acc.desc}</div>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="md:col-span-7">
          <div className="card-surface p-8">
            <div className="flex items-center gap-2 border-b border-slate-200 pb-4 mb-6">
              <button
                id="tab-login"
                type="button"
                onClick={() => {
                  setMode('login')
                  setError(null)
                }}
                className={`px-3 py-1.5 rounded-md text-sm font-medium cursor-pointer ${
                  mode === 'login' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Sign in
              </button>
              <button
                id="tab-register"
                type="button"
                onClick={() => {
                  setMode('register')
                  setEmail('')
                  setPassword('')
                  setError(null)
                }}
                className={`px-3 py-1.5 rounded-md text-sm font-medium cursor-pointer ${
                  mode === 'register' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Candidate Registration
              </button>
            </div>

            {error && (
              <div
                id="auth-error"
                role="alert"
                className="mb-5 p-3 rounded-lg bg-rose-50 border border-rose-200 text-sm text-rose-800"
              >
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === 'register' && (
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="first-name" className="block text-xs font-medium text-slate-700 mb-1.5">
                      First name
                    </label>
                    <input
                      id="first-name"
                      type="text"
                      required
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                      className="input-field"
                      placeholder="Alex"
                    />
                  </div>
                  <div>
                    <label htmlFor="last-name" className="block text-xs font-medium text-slate-700 mb-1.5">
                      Last name
                    </label>
                    <input
                      id="last-name"
                      type="text"
                      required
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                      className="input-field"
                      placeholder="Morgan"
                    />
                  </div>
                </div>
              )}

              <div>
                <label htmlFor="email" className="block text-xs font-medium text-slate-700 mb-1.5">
                  Email address
                </label>
                <input
                  id="email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="input-field"
                  placeholder="name@peopleos.io"
                />
              </div>

              <div>
                <label htmlFor="password" className="block text-xs font-medium text-slate-700 mb-1.5">
                  Password
                </label>
                <input
                  id="password"
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="input-field"
                  placeholder="••••••••"
                />
              </div>

              <button id="btn-auth-submit" type="submit" disabled={submitting} className="btn-primary w-full py-2.5 mt-2">
                <Lock className="w-4 h-4" />
                {submitting ? 'Authenticating...' : mode === 'login' ? 'Sign in to PeopleOS' : 'Create Candidate Account'}
              </button>
            </form>
          </div>
        </div>
      </div>
      <div className="max-w-4xl w-full mx-auto">
        <WatermarkFooter compact />
      </div>
    </div>
  )
}
