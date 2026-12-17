import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BarChart3,
  Lock,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShieldOff,
  Sparkles,
  Users,
} from 'lucide-react'
import {
  apiFetch,
  type AttritionDashboard,
  type InterviewThemes,
  type PaginatedPeople,
  type StayExitInterviewItem,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const RISK_STYLES: Record<string, string> = {
  low: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  moderate: 'bg-amber-50 text-amber-800 border-amber-200',
  elevated: 'bg-rose-50 text-rose-800 border-rose-200',
  suppressed_privacy: 'bg-slate-100 text-slate-700 border-slate-200',
}

export function AttritionDashboardPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const [showLogInterview, setShowLogInterview] = useState(false)
  const [ivForm, setIvForm] = useState({
    person_id: '',
    interview_type: 'stay' as 'stay' | 'exit',
    conducted_at: new Date().toISOString().slice(0, 10),
    primary_drivers: 'career_growth, workload_balance',
    themes: 'mentorship, career_growth',
    structured_notes: '',
    attrition_reason_category: '',
  })

  const { data: dashboard, isLoading } = useQuery({
    queryKey: ['attrition-dashboard'],
    queryFn: () => apiFetch<AttritionDashboard>('/retention/attrition/dashboard'),
  })

  const { data: interviews } = useQuery({
    queryKey: ['stay-exit-interviews'],
    queryFn: () => apiFetch<StayExitInterviewItem[]>('/retention/interviews'),
    enabled: isHrAdmin,
  })

  const { data: themes } = useQuery({
    queryKey: ['interview-themes'],
    queryFn: () => apiFetch<InterviewThemes>('/retention/interviews/themes'),
  })

  const { data: people } = useQuery({
    queryKey: ['people-for-retention'],
    queryFn: () => apiFetch<PaginatedPeople>('/people?page_size=50'),
    enabled: isHrAdmin && showLogInterview,
  })

  const recomputeMutation = useMutation({
    mutationFn: () => apiFetch('/retention/attrition/recompute', { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['attrition-dashboard'] }),
  })

  const createInterviewMutation = useMutation({
    mutationFn: () =>
      apiFetch<StayExitInterviewItem>('/retention/interviews', {
        method: 'POST',
        body: JSON.stringify({
          person_id: ivForm.person_id,
          interview_type: ivForm.interview_type,
          conducted_at: ivForm.conducted_at,
          primary_drivers: ivForm.primary_drivers.split(',').map((s) => s.trim()).filter(Boolean),
          themes: ivForm.themes.split(',').map((s) => s.trim()).filter(Boolean),
          structured_notes: ivForm.structured_notes,
          attrition_reason_category: ivForm.attrition_reason_category || null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['stay-exit-interviews'] })
      queryClient.invalidateQueries({ queryKey: ['interview-themes'] })
      setShowLogInterview(false)
      setIvForm({ ...ivForm, structured_notes: '' })
    },
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Team Attrition-Risk & Retention Insights</h1>
          <p className="text-sm text-slate-500 mt-1">
            Aggregated strictly at team level (minimum group size 5) using only non-protected organizational signals.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {isHrAdmin && (
            <>
              <button
                id="btn-recompute-attrition"
                type="button"
                onClick={() => recomputeMutation.mutate()}
                disabled={recomputeMutation.isPending}
                className="btn-secondary text-xs"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                {recomputeMutation.isPending ? 'Recomputing...' : 'Recompute Insights'}
              </button>
              <button
                id="btn-log-stay-exit"
                type="button"
                onClick={() => setShowLogInterview(true)}
                className="btn-primary text-xs"
              >
                <Plus className="w-3.5 h-3.5" />
                Log Stay / Exit Interview
              </button>
            </>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-lg bg-emerald-50/70 border border-emerald-200 text-xs text-emerald-950">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-700 shrink-0" />
          <span>
            <strong>Privacy & Ethical AI Guarantee:</strong> Minimum group size <strong>{dashboard?.min_group_size || 5}</strong>{' '}
            + complement suppression active · Protected attributes used: <strong>No</strong> · Advisory team-level insights only.
          </span>
        </div>
        {dashboard && (
          <span className="font-mono text-[11px] text-emerald-900">
            {dashboard.eligible_teams_count} eligible · {dashboard.suppressed_teams_count} privacy-suppressed
          </span>
        )}
      </div>

      {isLoading ? (
        <div className="py-10 text-center text-sm text-slate-500">Computing team-level attrition insights...</div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {(dashboard?.teams || []).map((team) =>
            team.suppressed ? (
              <section
                key={team.team_id}
                data-privacy-shield={team.team_name}
                className="card-surface p-6 bg-slate-50/80 border-dashed border-slate-300 flex flex-col justify-between gap-4"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <ShieldOff className="w-4 h-4 text-amber-700" />
                      <h2 className="text-base font-semibold text-slate-900">{team.team_name}</h2>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {team.department_name} · Headcount: {team.headcount}
                    </p>
                  </div>
                  <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${RISK_STYLES.suppressed_privacy}`}>
                    Privacy Shield
                  </span>
                </div>

                <div className="p-4 rounded-lg bg-white border border-slate-200 text-xs text-slate-600 leading-relaxed space-y-1">
                  <div className="font-semibold text-slate-800">Attrition Score & Signals Suppressed</div>
                  <p>{team.suppression_reason}</p>
                </div>
              </section>
            ) : (
              <section
                key={team.team_id}
                data-attrition-team={team.team_name}
                className="card-surface p-6 space-y-4"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <BarChart3 className="w-4 h-4 text-[#1E40AF]" />
                      <h2 className="text-base font-semibold text-slate-900">{team.team_name}</h2>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5 flex items-center gap-1.5">
                      <span>{team.department_name}</span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1">
                        <Users className="w-3 h-3" />
                        {team.headcount} active employees
                      </span>
                    </p>
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border capitalize ${
                      RISK_STYLES[team.risk_band]
                    }`}
                  >
                    {team.risk_band} risk ({Math.round((team.risk_score || 0) * 100)}%)
                  </span>
                </div>

                <div className="w-full h-2.5 rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className={`h-full transition-all ${
                      team.risk_band === 'elevated'
                        ? 'bg-rose-600'
                        : team.risk_band === 'moderate'
                        ? 'bg-amber-500'
                        : 'bg-emerald-600'
                    }`}
                    style={{ width: `${Math.round((team.risk_score || 0) * 100)}%` }}
                  />
                </div>

                <div className="space-y-2">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Non-Protected Team Signals
                  </div>
                  {team.contributing_factors.map((f, idx) => (
                    <div key={idx} className="p-2.5 rounded-lg bg-slate-50 border border-slate-200/80 text-xs text-slate-700">
                      {f.summary}
                    </div>
                  ))}
                </div>

                {team.ai_narrative_insight && (
                  <div className="p-3.5 rounded-lg bg-[#EFF4FF]/60 border border-[#BFDBFE] text-xs space-y-1">
                    <div className="flex items-center gap-1.5 font-semibold text-[#1E3A8A]">
                      <Sparkles className="w-3.5 h-3.5" />
                      AI Team-Level Coaching Insight (Advisory Only)
                    </div>
                    <p className="text-slate-800 leading-relaxed">{team.ai_narrative_insight}</p>
                  </div>
                )}
              </section>
            ),
          )}
        </div>
      )}

      {/* Stay & Exit Interview Themes + Encrypted Log */}
      <section className="card-surface p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Lock className="w-4 h-4 text-[#1E40AF]" />
            <h2 className="text-base font-semibold text-slate-900">Stay & Exit Interviews</h2>
          </div>
          {themes && (
            <span className="text-xs text-slate-500">
              {themes.suppressed
                ? `Aggregated themes suppressed (${themes.interview_count} < 5 interviews)`
                : `${themes.interview_count} interviews analyzed`}
            </span>
          )}
        </div>

        {themes?.suppressed && (
          <div className="p-3 rounded-lg bg-amber-50/70 border border-amber-200 text-xs text-amber-900">
            {themes.suppression_reason}
          </div>
        )}

        {isHrAdmin && (interviews || []).length > 0 && (
          <div className="divide-y divide-slate-100">
            {(interviews || []).map((iv) => (
              <article key={iv.id} className="py-3.5 space-y-1.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-900">{iv.person_name}</span>
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono uppercase text-[10px]">
                      {iv.interview_type} interview
                    </span>
                    <span className="text-slate-400">Conducted {iv.conducted_at} by {iv.interviewer_name}</span>
                  </div>
                  <span className="text-[11px] font-mono text-emerald-700">AES-256-GCM decrypted (audited)</span>
                </div>
                <p className="text-slate-700 leading-relaxed">{iv.structured_notes}</p>
                {iv.themes.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {iv.themes.map((t) => (
                      <span key={t} className="px-2 py-0.5 rounded bg-slate-100 text-slate-600 text-[11px]">
                        #{t}
                      </span>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      {showLogInterview && (
        <div className="fixed inset-0 bg-slate-900/45 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-3.5">
            <h2 className="text-lg font-semibold text-slate-900">Log Stay / Exit Interview</h2>
            <p className="text-xs text-slate-500">Notes are encrypted with AES-256-GCM before storage.</p>
            <select
              id="iv-person-select"
              className="input-field"
              value={ivForm.person_id}
              onChange={(e) => setIvForm({ ...ivForm, person_id: e.target.value })}
            >
              <option value="">Select Employee or Alumni...</option>
              {(people?.items || []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.full_name} ({p.lifecycle_stage})
                </option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2.5">
              <select
                id="iv-type-select"
                className="input-field"
                value={ivForm.interview_type}
                onChange={(e) => setIvForm({ ...ivForm, interview_type: e.target.value as 'stay' | 'exit' })}
              >
                <option value="stay">Stay Interview</option>
                <option value="exit">Exit Interview</option>
              </select>
              <input
                id="iv-date-input"
                type="date"
                className="input-field"
                value={ivForm.conducted_at}
                onChange={(e) => setIvForm({ ...ivForm, conducted_at: e.target.value })}
              />
            </div>
            <input
              id="iv-themes-input"
              className="input-field"
              placeholder="Themes (comma separated)"
              value={ivForm.themes}
              onChange={(e) => setIvForm({ ...ivForm, themes: e.target.value })}
            />
            <textarea
              id="iv-notes-textarea"
              rows={4}
              className="input-field"
              placeholder="Confidential structured interview notes (min 10 chars)..."
              value={ivForm.structured_notes}
              onChange={(e) => setIvForm({ ...ivForm, structured_notes: e.target.value })}
            />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowLogInterview(false)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-save-stay-exit"
                type="button"
                disabled={!ivForm.person_id || ivForm.structured_notes.trim().length < 10 || createInterviewMutation.isPending}
                onClick={() => createInterviewMutation.mutate()}
                className="btn-primary"
              >
                Save Encrypted Interview
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
