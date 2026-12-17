import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRightCircle, Eye, EyeOff, Lock, ShieldCheck } from 'lucide-react'
import { apiFetch, ApiError, type Person } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { StageBadge } from '../../components/Badges'

const NEXT_STAGE_OPTIONS: Record<string, string[]> = {
  candidate: ['employee', 'archived'],
  employee: ['alumni'],
  alumni: ['candidate'],
  archived: ['candidate'],
}

export function PersonProfilePage() {
  const { personId } = useParams<{ personId: string }>()
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [revealSensitive, setRevealSensitive] = useState(false)
  const [showTransition, setShowTransition] = useState(false)
  const [targetStage, setTargetStage] = useState('')
  const [decisionReason, setDecisionReason] = useState('')
  const [transitionError, setTransitionError] = useState<string | null>(null)

  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const { data: person, isLoading, error } = useQuery({
    queryKey: ['person', personId, revealSensitive],
    queryFn: () =>
      apiFetch<Person>(`/people/${personId}${revealSensitive ? '?include_sensitive=true' : ''}`),
    enabled: Boolean(personId),
  })

  const transitionMutation = useMutation({
    mutationFn: () =>
      apiFetch<Person>(`/people/${personId}/transition`, {
        method: 'POST',
        body: JSON.stringify({
          target_stage: targetStage,
          decision_reason: decisionReason,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['person', personId] })
      queryClient.invalidateQueries({ queryKey: ['people'] })
      setShowTransition(false)
      setDecisionReason('')
      setTransitionError(null)
    },
    onError: (err) => {
      setTransitionError(err instanceof ApiError ? err.message : 'Transition failed')
    },
  })

  if (isLoading) return <div className="py-12 text-center text-sm text-slate-500">Loading person profile...</div>
  if (error || !person) {
    return (
      <div className="card-surface p-6 text-sm text-rose-800 bg-rose-50 border-rose-200">
        Unable to load person profile ({error instanceof ApiError ? error.message : 'Access denied or not found'}).
      </div>
    )
  }

  const nextStages = NEXT_STAGE_OPTIONS[person.lifecycle_stage] || []

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <Link to="/people" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900">
          <ArrowLeft className="w-4 h-4" />
          Back to People Directory
        </Link>

        {isHrAdmin && nextStages.length > 0 && person.status !== 'anonymized' && (
          <button
            id="btn-open-transition"
            type="button"
            onClick={() => {
              setTargetStage(nextStages[0])
              setShowTransition(true)
            }}
            className="btn-primary"
          >
            <ArrowRightCircle className="w-4 h-4" />
            Transition Lifecycle Stage
          </button>
        )}
      </div>

      <div className="card-surface p-6 flex flex-wrap items-start justify-between gap-6">
        <div className="flex items-center gap-4">
          <div className="w-14 h-14 rounded-full bg-[#EFF4FF] text-[#1E40AF] flex items-center justify-center text-lg font-bold">
            {person.first_name[0]}
            {person.last_name[0]}
          </div>
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-semibold text-slate-900">{person.full_name}</h1>
              <StageBadge stage={person.lifecycle_stage} />
              <span className="text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-600 capitalize">{person.status}</span>
            </div>
            <p className="text-sm text-slate-600 mt-1">
              {[person.role_title, person.team_name, person.department_name].filter(Boolean).join(' · ') || 'No org role assigned'}
            </p>
            <p className="text-xs text-slate-500 mt-1">
              {person.work_email || 'No work email'} {person.manager_name ? `· Reports to ${person.manager_name}` : ''}
            </p>
          </div>
        </div>

        <div className="text-right text-xs text-slate-500 space-y-1">
          <div>Hire Date: <span className="font-medium text-slate-800">{person.hire_date || '—'}</span></div>
          {person.termination_date && (
            <div>Termination Date: <span className="font-medium text-slate-800">{person.termination_date}</span></div>
          )}
          <div className="font-mono text-[11px] text-slate-400">ID: {person.id.slice(0, 8)}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="card-surface p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#1E40AF]" />
              <h2 className="text-base font-semibold text-slate-900">Encrypted Sensitive PII</h2>
            </div>
            {person.can_view_sensitive && (
              <button
                id="btn-toggle-sensitive"
                type="button"
                onClick={() => setRevealSensitive((prev) => !prev)}
                className="btn-secondary text-xs py-1.5"
              >
                {revealSensitive ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                {revealSensitive ? 'Mask PII' : 'Reveal (Audited)'}
              </button>
            )}
          </div>

          {!person.can_view_sensitive ? (
            <p className="text-sm text-slate-500">
              Sensitive personal data is encrypted at rest and restricted under least-privilege policy.
            </p>
          ) : !revealSensitive ? (
            <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-600 space-y-1.5">
              <div className="font-medium text-slate-800">Fields protected by AES-256-GCM encryption</div>
              <p>
                Click <strong>Reveal (Audited)</strong> to decrypt authorized fields. Every decryption writes a{' '}
                <code className="font-mono">READ</code> entry to the immutable audit log.
              </p>
            </div>
          ) : (
            <dl id="sensitive-pii-panel" className="divide-y divide-slate-100 text-sm">
              {Object.entries(person.sensitive || {}).map(([key, val]) => {
                const labels: Record<string, string> = {
                  personal_email: 'Personal Email',
                  phone: 'Phone',
                  home_address: 'Home Address',
                  date_of_birth: 'Date of Birth',
                  national_id: 'National ID',
                  bank_details: 'Bank Details',
                  emergency_contact: 'Emergency Contact',
                  compensation: 'Compensation',
                }
                const formatVal = (k: string, v: unknown): string => {
                  if (v == null) return '—'
                  if (typeof v !== 'object') return String(v)
                  const obj = v as Record<string, unknown>
                  if (k === 'compensation' && typeof obj.base_salary === 'number') {
                    return `${obj.currency || 'USD'} $${obj.base_salary.toLocaleString()}${obj.bonus_target_pct ? ` · ${obj.bonus_target_pct}% target bonus` : ''}`
                  }
                  if (k === 'bank_details') {
                    return `${obj.bank || 'Bank'} · Routing ••••${obj.routing_last4 || ''} · Acct ••••${obj.account_last4 || ''}`
                  }
                  if (k === 'emergency_contact') {
                    return `${obj.name || ''} (${obj.relation || ''}) · ${obj.phone || ''}`
                  }
                  return JSON.stringify(v)
                }
                return (
                  <div key={key} className="py-2.5 flex justify-between gap-6">
                    <dt className="text-slate-500 shrink-0">{labels[key] || key.replace(/_/g, ' ')}</dt>
                    <dd className="font-mono text-xs text-slate-900 text-right">{formatVal(key, val)}</dd>
                  </div>
                )
              })}
            </dl>
          )}
        </section>

        <section className="card-surface p-6 space-y-4">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-700" />
            <h2 className="text-base font-semibold text-slate-900">Verified Skills & Competencies</h2>
          </div>
          {person.skills.length === 0 ? (
            <p className="text-sm text-slate-500">No skills recorded yet.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {person.skills.map((sk) => (
                <span
                  key={sk.id}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-100 text-slate-800 text-xs font-medium"
                >
                  <span>{sk.skill_name}</span>
                  <span className="text-slate-500">L{sk.proficiency_level}</span>
                </span>
              ))}
            </div>
          )}
        </section>
      </div>

      {showTransition && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Human-Gated Lifecycle Transition</h2>
            <p className="text-xs text-slate-600">
              All hiring, promotion, and termination transitions require an authenticated human actor and a documented
              reason recorded in the immutable audit log.
            </p>
            {transitionError && (
              <div className="p-3 rounded bg-rose-50 border border-rose-200 text-xs text-rose-800">{transitionError}</div>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Target Stage</label>
              <select
                id="transition-target-stage"
                className="input-field capitalize"
                value={targetStage}
                onChange={(e) => setTargetStage(e.target.value)}
              >
                {nextStages.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Documented Human Decision Reason</label>
              <textarea
                id="transition-reason"
                rows={3}
                className="input-field"
                placeholder="e.g., Offer signed and HR verified onboarding eligibility."
                value={decisionReason}
                onChange={(e) => setDecisionReason(e.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setShowTransition(false)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-confirm-transition"
                type="button"
                disabled={decisionReason.trim().length < 5 || transitionMutation.isPending}
                onClick={() => transitionMutation.mutate()}
                className="btn-primary"
              >
                {transitionMutation.isPending ? 'Recording decision...' : 'Confirm Human Decision'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
