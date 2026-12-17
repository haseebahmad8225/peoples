import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import {
  Calendar,
  CheckCircle2,
  ClipboardList,
  EyeOff,
  FileSignature,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  apiFetch,
  ApiError,
  type ApplicationItem,
  type InterviewItem,
  type JobPostingItem,
  type KanbanPipelineResponse,
  type PaginatedPeople,
  type ScorecardsListResponse,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const STAGE_COLUMNS = [
  { key: 'applied', label: 'Applied', accent: 'bg-slate-100 text-slate-700' },
  { key: 'screening', label: 'Screening', accent: 'bg-blue-50 text-blue-800' },
  { key: 'interview', label: 'Interview', accent: 'bg-amber-50 text-amber-800' },
  { key: 'offer', label: 'Offer', accent: 'bg-indigo-50 text-indigo-800' },
  { key: 'hired', label: 'Hired', accent: 'bg-emerald-50 text-emerald-800' },
  { key: 'rejected', label: 'Rejected', accent: 'bg-rose-50 text-rose-800' },
]

const DECISION_STAGES = new Set(['offer', 'hired', 'rejected'])

export function AtsPipelinePage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()

  const [selectedJobId, setSelectedJobId] = useState(searchParams.get('jobId') || '')
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null)
  const [drawerTab, setDrawerTab] = useState<'match' | 'interviews' | 'scorecards'>('match')

  // Human Decision Stage Move modal state
  const [pendingDecision, setPendingDecision] = useState<{ app: ApplicationItem; targetStage: string } | null>(null)
  const [decisionReason, setDecisionReason] = useState('')
  const [decisionError, setDecisionError] = useState<string | null>(null)

  // Schedule Interview state
  const [ivStage, setIvStage] = useState('Hiring Manager Technical Screen')
  const [ivDate, setIvDate] = useState(new Date(Date.now() + 3 * 86400_000).toISOString().slice(0, 16))
  const [ivInterviewerId, setIvInterviewerId] = useState('')

  // Structured Scorecard state
  const [scInterviewId, setScInterviewId] = useState('')
  const [scTech, setScTech] = useState(4)
  const [scDesign, setScDesign] = useState(4)
  const [scCollab, setScCollab] = useState(5)
  const [scOverall, setScOverall] = useState(4)
  const [scRec, setScRec] = useState<'strong_yes' | 'yes' | 'no' | 'strong_no'>('yes')
  const [scStrengths, setScStrengths] = useState('')
  const [scConcerns, setScConcerns] = useState('')
  const [drawerError, setDrawerError] = useState<string | null>(null)

  const { data: jobs } = useQuery({
    queryKey: ['hiring-jobs'],
    queryFn: () => apiFetch<JobPostingItem[]>('/hiring/jobs'),
  })

  const accessibleJobs = (jobs || []).filter((j) => j.can_view_pipeline !== false)

  useEffect(() => {
    if (accessibleJobs.length > 0 && (!selectedJobId || !accessibleJobs.some((j) => j.id === selectedJobId))) {
      setSelectedJobId(accessibleJobs[0].id)
    }
  }, [accessibleJobs, selectedJobId])

  const { data: pipeline, isLoading, error } = useQuery({
    queryKey: ['hiring-pipeline', selectedJobId],
    queryFn: () => apiFetch<KanbanPipelineResponse>(`/hiring/jobs/${selectedJobId}/pipeline`),
    enabled: Boolean(selectedJobId),
  })

  const allApps: ApplicationItem[] = pipeline ? Object.values(pipeline.columns).flat() : []
  const selectedApp = allApps.find((a) => a.id === selectedAppId) || null

  const canManage =
    user?.system_role === 'admin' ||
    user?.system_role === 'hr' ||
    (pipeline?.job.hiring_manager_id === user?.person_id)

  const { data: interviews } = useQuery({
    queryKey: ['app-interviews', selectedAppId],
    queryFn: () => apiFetch<InterviewItem[]>(`/hiring/applications/${selectedAppId}/interviews`),
    enabled: Boolean(selectedAppId),
  })

  const { data: scorecardsRes } = useQuery({
    queryKey: ['app-scorecards', selectedAppId],
    queryFn: () => apiFetch<ScorecardsListResponse>(`/hiring/applications/${selectedAppId}/scorecards`),
    enabled: Boolean(selectedAppId),
  })

  const { data: employees } = useQuery({
    queryKey: ['people-employees-hiring'],
    queryFn: () => apiFetch<PaginatedPeople>('/people?lifecycle_stage=employee&page_size=50'),
    enabled: Boolean(selectedAppId && canManage),
  })

  useEffect(() => {
    if (interviews && interviews.length > 0 && !scInterviewId) {
      setScInterviewId(interviews[0].id)
    }
  }, [interviews, scInterviewId])

  const moveStageMutation = useMutation({
    mutationFn: ({ appId, stage, reason }: { appId: string; stage: string; reason?: string }) =>
      apiFetch<ApplicationItem>(`/hiring/applications/${appId}/stage`, {
        method: 'PATCH',
        body: JSON.stringify({ stage, decision_reason: reason || null }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['hiring-pipeline', selectedJobId] })
      setPendingDecision(null)
      setDecisionReason('')
      setDecisionError(null)
    },
    onError: (err) => setDecisionError(err instanceof ApiError ? err.message : 'Stage move failed'),
  })

  const rematchMutation = useMutation({
    mutationFn: (appId: string) => apiFetch<ApplicationItem>(`/hiring/applications/${appId}/match`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['hiring-pipeline', selectedJobId] }),
  })

  const scheduleIvMutation = useMutation({
    mutationFn: (appId: string) => {
      const start = new Date(ivDate)
      const end = new Date(start.getTime() + 60 * 60_000)
      return apiFetch<InterviewItem>(`/hiring/applications/${appId}/interviews`, {
        method: 'POST',
        body: JSON.stringify({
          stage_name: ivStage,
          scheduled_start: start.toISOString(),
          scheduled_end: end.toISOString(),
          interviewer_person_ids: [ivInterviewerId || user?.person_id],
        }),
      })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['app-interviews', selectedAppId] })
      queryClient.invalidateQueries({ queryKey: ['hiring-pipeline', selectedJobId] })
      setDrawerError(null)
    },
    onError: (err) => setDrawerError(err instanceof ApiError ? err.message : 'Scheduling failed'),
  })

  const submitScorecardMutation = useMutation({
    mutationFn: (interviewId: string) =>
      apiFetch(`/hiring/interviews/${interviewId}/scorecards`, {
        method: 'POST',
        body: JSON.stringify({
          rubric_scores: [
            { criterion: 'Technical Depth', score: scTech },
            { criterion: 'System Design', score: scDesign },
            { criterion: 'Collaboration & Communication', score: scCollab },
          ],
          overall_rating: scOverall,
          recommendation: scRec,
          strengths: scStrengths,
          concerns: scConcerns || null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['app-scorecards', selectedAppId] })
      queryClient.invalidateQueries({ queryKey: ['app-interviews', selectedAppId] })
      queryClient.invalidateQueries({ queryKey: ['hiring-pipeline', selectedJobId] })
      setScStrengths('')
      setScConcerns('')
      setDrawerError(null)
    },
    onError: (err) => setDrawerError(err instanceof ApiError ? err.message : 'Scorecard submission failed'),
  })

  const handleStageSelect = (app: ApplicationItem, nextStage: string) => {
    if (nextStage === app.stage) return
    if (DECISION_STAGES.has(nextStage)) {
      setPendingDecision({ app, targetStage: nextStage })
      setDecisionReason('')
      setDecisionError(null)
    } else {
      moveStageMutation.mutate({ appId: app.id, stage: nextStage })
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">ATS Kanban Pipeline</h1>
          <p className="text-sm text-slate-500 mt-1">
            Anonymized AI skill matching with visible reasoning, blind structured scorecards, and human-gated hiring decisions.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <label htmlFor="pipeline-job-select" className="text-xs font-medium text-slate-600 whitespace-nowrap">
            Active Role:
          </label>
          <select
            id="pipeline-job-select"
            className="input-field w-72 py-1.5"
            value={selectedJobId}
            onChange={(e) => {
              setSelectedJobId(e.target.value)
              setSearchParams({ jobId: e.target.value })
              setSelectedAppId(null)
            }}
          >
            {accessibleJobs.map((j) => (
              <option key={j.id} value={j.id}>
                {j.title} ({j.applications_count})
              </option>
            ))}
          </select>
        </div>
      </div>

      {isLoading && <div className="py-10 text-center text-sm text-slate-500">Loading Kanban board...</div>}
      {error && (
        <div className="p-4 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900">
          {error instanceof ApiError ? error.message : 'Unable to load pipeline for this job.'}
        </div>
      )}

      {pipeline && (
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-3.5 items-start">
          {STAGE_COLUMNS.map((col) => {
            const cards = pipeline.columns[col.key] || []
            return (
              <div key={col.key} data-stage-column={col.key} className="bg-slate-100/75 rounded-xl border border-slate-200/90 p-2.5 space-y-2.5 min-h-[260px]">
                <div className="flex items-center justify-between px-1">
                  <span className={`px-2 py-0.5 rounded-md text-xs font-semibold ${col.accent}`}>{col.label}</span>
                  <span className="font-mono text-[11px] text-slate-500">{cards.length}</span>
                </div>

                <div className="space-y-2.5">
                  {cards.map((app) => (
                    <div
                      key={app.id}
                      data-candidate-card={app.candidate_name}
                      className="bg-white rounded-lg border border-slate-200 p-3 shadow-xs space-y-2.5 hover:border-slate-300 transition-colors"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedAppId(app.id)
                          setDrawerTab('match')
                          setScInterviewId('')
                          setDrawerError(null)
                        }}
                        className="text-left w-full cursor-pointer"
                      >
                        <div className="text-sm font-semibold text-slate-900 hover:text-[#1E40AF]">
                          {app.candidate_name}
                        </div>
                        {app.ai_match_score !== null && (
                          <div className="inline-flex items-center gap-1 mt-1 px-2 py-0.5 rounded-full bg-[#EFF4FF] text-[#1E40AF] text-[11px] font-medium">
                            <Sparkles className="w-3 h-3" />
                            AI Match: {app.ai_match_score}/100
                          </div>
                        )}
                      </button>

                      <div className="flex items-center justify-between text-[11px] text-slate-500">
                        <span>{app.interviews_count} iv</span>
                        <span>{app.scorecards_count} scorecard{app.scorecards_count === 1 ? '' : 's'}</span>
                      </div>

                      {canManage && (
                        <select
                          aria-label={`Move stage for ${app.candidate_name}`}
                          className="input-field py-1 text-xs"
                          value={app.stage}
                          onChange={(e) => handleStageSelect(app, e.target.value)}
                        >
                          {STAGE_COLUMNS.map((s) => (
                            <option key={s.key} value={s.key}>
                              Stage: {s.label}
                            </option>
                          ))}
                        </select>
                      )}

                      {app.stage === 'offer' && canManage && (
                        <Link
                          to="/offers"
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-[#1E40AF] hover:underline"
                        >
                          <FileSignature className="w-3 h-3" />
                          Draft / Manage Offer →
                        </Link>
                      )}
                    </div>
                  ))}
                  {cards.length === 0 && (
                    <div className="py-6 text-center text-[11px] text-slate-400">No candidates</div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Human Hiring Decision Reason Modal */}
      {pendingDecision && (
        <div className="fixed inset-0 bg-slate-900/45 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Human Hiring Decision Required</h2>
            <p className="text-xs text-slate-600">
              Moving <strong>{pendingDecision.app.candidate_name}</strong> to{' '}
              <strong className="uppercase">{pendingDecision.targetStage}</strong> requires a documented human decision
              reason recorded in the immutable audit log. AI suggestions are advisory only.
            </p>
            {decisionError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{decisionError}</div>}
            <textarea
              id="decision-reason-input"
              rows={3}
              className="input-field"
              placeholder="Document the evidence-based human hiring decision reason (min 5 chars)..."
              value={decisionReason}
              onChange={(e) => setDecisionReason(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPendingDecision(null)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-confirm-stage-decision"
                type="button"
                disabled={decisionReason.trim().length < 5 || moveStageMutation.isPending}
                onClick={() =>
                  moveStageMutation.mutate({
                    appId: pendingDecision.app.id,
                    stage: pendingDecision.targetStage,
                    reason: decisionReason,
                  })
                }
                className="btn-primary"
              >
                <ShieldCheck className="w-4 h-4" />
                Record Human Decision
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Candidate Evaluation Modal (Anonymized Match / Interviews / Blind Scorecards) */}
      {selectedApp && (
        <div className="fixed inset-0 bg-slate-900/45 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-4xl w-full p-6 space-y-5 max-h-[90vh] overflow-y-auto">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">{selectedApp.candidate_name}</h2>
                <p className="text-xs text-slate-500">
                  {selectedApp.job_title} · Stage: <strong className="capitalize text-slate-800">{selectedApp.stage}</strong>
                </p>
              </div>
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-1">
                  <button
                    id="tab-app-match"
                    type="button"
                    onClick={() => setDrawerTab('match')}
                    className={`px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                      drawerTab === 'match' ? 'bg-slate-900 text-white' : 'text-slate-600'
                    }`}
                  >
                    Anonymized Match
                  </button>
                  <button
                    id="tab-app-interviews"
                    type="button"
                    onClick={() => setDrawerTab('interviews')}
                    className={`px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                      drawerTab === 'interviews' ? 'bg-slate-900 text-white' : 'text-slate-600'
                    }`}
                  >
                    Interviews ({interviews?.length ?? selectedApp.interviews_count})
                  </button>
                  <button
                    id="tab-app-scorecards"
                    type="button"
                    onClick={() => setDrawerTab('scorecards')}
                    className={`px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                      drawerTab === 'scorecards' ? 'bg-slate-900 text-white' : 'text-slate-600'
                    }`}
                  >
                    Scorecards ({selectedApp.scorecards_count})
                  </button>
                </div>
                <button type="button" onClick={() => setSelectedAppId(null)} className="btn-secondary text-xs">
                  Close
                </button>
              </div>
            </div>

            {drawerError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{drawerError}</div>}

            {drawerTab === 'match' && (
              <div className="space-y-4">
                <div className="p-4 rounded-lg bg-[#EFF4FF]/60 border border-[#BFDBFE] space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1E3A8A]">
                      <Sparkles className="w-4 h-4" />
                      AI Resume-to-Role Match ({selectedApp.ai_match_score ?? '—'}/100) — Advisory Only
                    </span>
                    {canManage && (
                      <button
                        id="btn-rerun-match"
                        type="button"
                        disabled={rematchMutation.isPending}
                        onClick={() => rematchMutation.mutate(selectedApp.id)}
                        className="btn-secondary text-xs py-1"
                      >
                        <RefreshCw className="w-3 h-3" />
                        Re-run Anonymized Match
                      </button>
                    )}
                  </div>
                  <p id="ai-match-explanation" className="text-xs text-slate-800 leading-relaxed">
                    {selectedApp.ai_match_explanation || 'No match explanation available yet.'}
                  </p>
                  {selectedApp.ai_match_rubric && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {(selectedApp.ai_match_rubric.matched_skills || []).map((sk) => (
                        <span key={sk} className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[11px] font-medium">
                          ✓ {sk}
                        </span>
                      ))}
                      {(selectedApp.ai_match_rubric.missing_skills || []).map((sk) => (
                        <span key={sk} className="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 text-[11px] font-medium">
                          Probe: {sk}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                      <ShieldCheck className="w-4 h-4 text-emerald-700" />
                      Anonymized Resume Text Sent to LLMService
                    </span>
                    {selectedApp.anonymization_report && (
                      <span className="font-mono text-[11px] text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded">
                        {selectedApp.anonymization_report.total_redactions} PII / proxy tokens redacted before LLM
                      </span>
                    )}
                  </div>
                  <pre
                    id="anonymized-resume-preview"
                    className="p-4 rounded-lg bg-slate-50 border border-slate-200 font-mono text-xs text-slate-800 whitespace-pre-wrap leading-relaxed"
                  >
                    {selectedApp.anonymized_resume_text || 'No anonymized resume text available.'}
                  </pre>
                </div>
              </div>
            )}

            {drawerTab === 'interviews' && (
              <div className="space-y-4">
                {canManage && (
                  <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-2.5 items-end">
                    <div>
                      <label className="block text-xs text-slate-600 mb-1">Stage Name</label>
                      <input
                        id="iv-stage-input"
                        className="input-field text-xs"
                        value={ivStage}
                        onChange={(e) => setIvStage(e.target.value)}
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-slate-600 mb-1">Start Date/Time</label>
                      <input
                        id="iv-start-input"
                        type="datetime-local"
                        className="input-field text-xs"
                        value={ivDate}
                        onChange={(e) => setIvDate(e.target.value)}
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-slate-600 mb-1">Interviewer</label>
                      <select
                        id="iv-interviewer-select"
                        className="input-field text-xs"
                        value={ivInterviewerId}
                        onChange={(e) => setIvInterviewerId(e.target.value)}
                      >
                        <option value="">Myself</option>
                        {(employees?.items || []).map((e) => (
                          <option key={e.id} value={e.id}>
                            {e.full_name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <button
                      id="btn-schedule-interview"
                      type="button"
                      disabled={scheduleIvMutation.isPending}
                      onClick={() => scheduleIvMutation.mutate(selectedApp.id)}
                      className="btn-primary text-xs"
                    >
                      <Calendar className="w-3.5 h-3.5" />
                      Schedule
                    </button>
                  </div>
                )}

                <div className="space-y-2.5">
                  {(interviews || []).map((iv) => (
                    <div key={iv.id} className="p-4 rounded-lg border border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs">
                      <div>
                        <div className="font-semibold text-slate-900">{iv.stage_name}</div>
                        <div className="text-slate-500 mt-0.5">
                          {new Date(iv.scheduled_start).toLocaleString()} · Interviewers: {iv.interviewer_names.join(', ')}
                        </div>
                        <div className="font-mono text-[11px] text-slate-400 mt-0.5">{iv.location_or_link}</div>
                      </div>
                      <span className="px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-800 border border-blue-200 capitalize">
                        {iv.status} · {iv.scorecards_submitted} scorecard{iv.scorecards_submitted === 1 ? '' : 's'}
                      </span>
                    </div>
                  ))}
                  {(interviews || []).length === 0 && (
                    <div className="py-6 text-center text-xs text-slate-500">No interviews scheduled yet.</div>
                  )}
                </div>
              </div>
            )}

            {drawerTab === 'scorecards' && (
              <div className="space-y-5">
                {scorecardsRes?.blind_mode_locked && (
                  <div id="blind-scorecard-banner" className="p-4 rounded-lg bg-amber-50 border border-amber-200 flex items-center gap-2.5 text-xs text-amber-900">
                    <EyeOff className="w-4 h-4 shrink-0 text-amber-700" />
                    <span>{scorecardsRes.blind_mode_message}</span>
                  </div>
                )}

                {(interviews || []).length > 0 && (
                  <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-3">
                    <div className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                      <ClipboardList className="w-4 h-4 text-[#1E40AF]" />
                      Submit Structured Interview Scorecard
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5 text-xs">
                      <div>
                        <label className="block text-slate-600 mb-1">Technical (1–5)</label>
                        <input id="sc-tech" type="number" min={1} max={5} className="input-field py-1 text-xs" value={scTech} onChange={(e) => setScTech(Number(e.target.value))} />
                      </div>
                      <div>
                        <label className="block text-slate-600 mb-1">System Design (1–5)</label>
                        <input id="sc-design" type="number" min={1} max={5} className="input-field py-1 text-xs" value={scDesign} onChange={(e) => setScDesign(Number(e.target.value))} />
                      </div>
                      <div>
                        <label className="block text-slate-600 mb-1">Collaboration (1–5)</label>
                        <input id="sc-collab" type="number" min={1} max={5} className="input-field py-1 text-xs" value={scCollab} onChange={(e) => setScCollab(Number(e.target.value))} />
                      </div>
                      <div>
                        <label className="block text-slate-600 mb-1">Recommendation</label>
                        <select id="sc-rec" className="input-field py-1 text-xs" value={scRec} onChange={(e) => setScRec(e.target.value as typeof scRec)}>
                          <option value="strong_yes">Strong Yes</option>
                          <option value="yes">Yes</option>
                          <option value="no">No</option>
                          <option value="strong_no">Strong No</option>
                        </select>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      <input
                        id="sc-strengths"
                        className="input-field text-xs"
                        placeholder="Key strengths observed (required)..."
                        value={scStrengths}
                        onChange={(e) => setScStrengths(e.target.value)}
                      />
                      <input
                        id="sc-concerns"
                        className="input-field text-xs"
                        placeholder="Open questions / areas to probe (optional)..."
                        value={scConcerns}
                        onChange={(e) => setScConcerns(e.target.value)}
                      />
                    </div>
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-xs">
                        <label htmlFor="sc-overall" className="text-slate-600">Overall Rating:</label>
                        <select id="sc-overall" className="input-field w-20 py-1 text-xs" value={scOverall} onChange={(e) => setScOverall(Number(e.target.value))}>
                          {[5, 4, 3, 2, 1].map((n) => (
                            <option key={n} value={n}>{n} / 5</option>
                          ))}
                        </select>
                      </div>
                      <button
                        id="btn-submit-scorecard"
                        type="button"
                        disabled={!scInterviewId || scStrengths.trim().length < 5 || submitScorecardMutation.isPending}
                        onClick={() => submitScorecardMutation.mutate(scInterviewId)}
                        className="btn-primary text-xs"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Submit Scorecard
                      </button>
                    </div>
                  </div>
                )}

                <div className="space-y-3">
                  {(scorecardsRes?.items || []).map((sc) => (
                    <article key={sc.id} className="p-4 rounded-lg border border-slate-200 space-y-2 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-900">{sc.interviewer_name}</span>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-slate-800">{sc.overall_rating} / 5</span>
                          <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 uppercase font-mono text-[10px]">
                            {sc.recommendation.replace('_', ' ')}
                          </span>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {sc.rubric_scores.map((r, idx) => (
                          <span key={idx} className="px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                            {r.criterion}: <strong>{r.score}/5</strong>
                          </span>
                        ))}
                      </div>
                      <p className="text-slate-700"><strong>Strengths:</strong> {sc.strengths}</p>
                      {sc.concerns && <p className="text-slate-600"><strong>Concerns:</strong> {sc.concerns}</p>}
                    </article>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
