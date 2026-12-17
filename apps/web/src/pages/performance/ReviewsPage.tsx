import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Award, CheckCircle2, Copy, Send, ShieldCheck, Sparkles, UserCheck } from 'lucide-react'
import {
  apiFetch,
  ApiError,
  type PerformanceReviewItem,
  type ReviewCycleItem,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const REVIEW_STATUS_STYLES: Record<string, string> = {
  not_started: 'bg-slate-100 text-slate-700 border-slate-200',
  self_submitted: 'bg-blue-50 text-blue-800 border-blue-200',
  ai_draft_ready: 'bg-cyan-50 text-cyan-800 border-cyan-200',
  manager_editing: 'bg-amber-50 text-amber-800 border-amber-200',
  approved: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  shared_with_employee: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  acknowledged: 'bg-emerald-100 text-emerald-900 border-emerald-300',
}

export function ReviewsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()

  const [activeReviewId, setActiveReviewId] = useState<string | null>(null)
  const [selfText, setSelfText] = useState('')
  const [managerSummary, setManagerSummary] = useState('')
  const [rating, setRating] = useState<number>(4)
  const [promoRec, setPromoRec] = useState(false)
  const [studioError, setStudioError] = useState<string | null>(null)

  const { data: cycles } = useQuery({
    queryKey: ['review-cycles'],
    queryFn: () => apiFetch<ReviewCycleItem[]>('/performance/cycles'),
  })

  const { data: reviews, isLoading } = useQuery({
    queryKey: ['performance-reviews'],
    queryFn: () => apiFetch<PerformanceReviewItem[]>('/performance/reviews'),
  })

  const activeReview = (reviews || []).find((r) => r.id === activeReviewId) || null

  const openStudio = (rev: PerformanceReviewItem) => {
    setActiveReviewId(rev.id)
    setSelfText(rev.self_assessment || '')
    setManagerSummary(rev.manager_final_summary || '')
    setRating(rev.rating || 4)
    setPromoRec(rev.promotion_recommended)
    setStudioError(null)
  }

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['performance-reviews'] })
  }

  const selfSubmitMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<PerformanceReviewItem>(`/performance/reviews/${id}/self-assessment`, {
        method: 'POST',
        body: JSON.stringify({ self_assessment: selfText }),
      }),
    onSuccess: () => {
      invalidate()
      setStudioError(null)
    },
    onError: (err) => setStudioError(err instanceof ApiError ? err.message : 'Submission failed'),
  })

  const aiDraftMutation = useMutation({
    mutationFn: (id: string) => apiFetch<PerformanceReviewItem>(`/performance/reviews/${id}/ai-draft`, { method: 'POST' }),
    onSuccess: () => {
      invalidate()
      setStudioError(null)
    },
    onError: (err) => setStudioError(err instanceof ApiError ? err.message : 'AI draft failed'),
  })

  const managerEditMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<PerformanceReviewItem>(`/performance/reviews/${id}/manager-edit`, {
        method: 'PATCH',
        body: JSON.stringify({
          manager_final_summary: managerSummary,
          rating,
          promotion_recommended: promoRec,
        }),
      }),
    onSuccess: () => {
      invalidate()
      setStudioError(null)
    },
    onError: (err) => setStudioError(err instanceof ApiError ? err.message : 'Save failed'),
  })

  const approveMutation = useMutation({
    mutationFn: (id: string) => apiFetch<PerformanceReviewItem>(`/performance/reviews/${id}/approve`, { method: 'POST' }),
    onSuccess: () => {
      invalidate()
      setStudioError(null)
    },
    onError: (err) => setStudioError(err instanceof ApiError ? err.message : 'Approval blocked'),
  })

  const shareMutation = useMutation({
    mutationFn: (id: string) => apiFetch<PerformanceReviewItem>(`/performance/reviews/${id}/share`, { method: 'POST' }),
    onSuccess: () => {
      invalidate()
      setStudioError(null)
    },
    onError: (err) => setStudioError(err instanceof ApiError ? err.message : 'Share failed'),
  })

  const ackMutation = useMutation({
    mutationFn: (id: string) => apiFetch<PerformanceReviewItem>(`/performance/reviews/${id}/acknowledge`, { method: 'POST' }),
    onSuccess: () => {
      invalidate()
      setStudioError(null)
    },
    onError: (err) => setStudioError(err instanceof ApiError ? err.message : 'Acknowledge failed'),
  })

  const isManagerView = (rev: PerformanceReviewItem) =>
    user?.system_role === 'admin' || user?.system_role === 'hr' || user?.person_id === rev.manager_person_id

  const isUneditedCopy =
    Boolean(activeReview?.ai_draft_summary) &&
    managerSummary.trim().replace(/\s+/g, ' ').toLowerCase() ===
      (activeReview?.ai_draft_summary || '').trim().replace(/\s+/g, ' ').toLowerCase()

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Review Cycles & Human-Approved AI Summaries</h1>
        <p className="text-sm text-slate-500 mt-1">
          AI drafts review summaries from non-protected OKRs and feedback; human managers must meaningfully edit and
          approve before sharing.
        </p>
      </div>

      {(cycles || []).length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {(cycles || []).map((c) => (
            <div key={c.id} className="card-surface p-5 flex items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <Award className="w-4 h-4 text-[#1E40AF]" />
                  <h2 className="text-sm font-semibold text-slate-900">{c.name}</h2>
                  <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-800 border border-emerald-200 capitalize">
                    {c.status}
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-1">
                  Period: {c.period_start} → {c.period_end} · Manager Due: {c.manager_review_due}
                </p>
              </div>
              <span className="font-mono text-xs text-slate-600">{c.reviews_count} reviews</span>
            </div>
          ))}
        </div>
      )}

      <div className="card-surface overflow-hidden">
        {isLoading ? (
          <div className="py-10 text-center text-sm text-slate-500">Loading performance reviews...</div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                <th className="py-3 px-4">Employee</th>
                <th className="py-3 px-4">Manager</th>
                <th className="py-3 px-4">Cycle</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Rating</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E7EC] text-sm">
              {(reviews || []).map((rev) => (
                <tr key={rev.id} className="hover:bg-slate-50/70">
                  <td className="py-3.5 px-4 font-medium text-slate-900 whitespace-nowrap">{rev.subject_name}</td>
                  <td className="py-3.5 px-4 text-slate-600 whitespace-nowrap">{rev.manager_name}</td>
                  <td className="py-3.5 px-4 text-xs text-slate-600">{rev.cycle_name}</td>
                  <td className="py-3.5 px-4">
                    <span
                      className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium border whitespace-nowrap ${
                        REVIEW_STATUS_STYLES[rev.status] || 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {rev.status.replace(/_/g, ' ')}
                    </span>
                  </td>
                  <td className="py-3.5 px-4 font-mono text-xs text-slate-700">
                    {rev.rating ? `${rev.rating} / 5` : '—'}
                  </td>
                  <td className="py-3.5 px-4 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => openStudio(rev)}
                      className="btn-secondary text-xs py-1 px-3 whitespace-nowrap"
                    >
                      Open Review
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Review Studio Modal */}
      {activeReview && (
        <div className="fixed inset-0 bg-slate-900/45 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-5xl w-full p-6 space-y-5 max-h-[92vh] overflow-y-auto">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">
                  {activeReview.subject_name} — {activeReview.cycle_name}
                </h2>
                <p className="text-xs text-slate-500">
                  Manager: {activeReview.manager_name} · Status:{' '}
                  <strong className="text-slate-800">{activeReview.status.replace(/_/g, ' ')}</strong>
                </p>
              </div>
              <button type="button" onClick={() => setActiveReviewId(null)} className="btn-secondary text-xs">
                Close
              </button>
            </div>

            {studioError && (
              <div id="review-studio-error" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">
                {studioError}
              </div>
            )}

            {isManagerView(activeReview) ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Left Column: Self-Assessment + AI Suggestion Draft */}
                <div className="space-y-4">
                  <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5">
                    <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Employee Self-Assessment
                    </div>
                    <p className="text-xs text-slate-700 leading-relaxed">
                      {activeReview.self_assessment || 'Employee has not submitted their self-assessment yet.'}
                    </p>
                  </div>

                  <div className="p-4 rounded-lg bg-[#EFF4FF]/60 border border-[#BFDBFE] space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1E3A8A]">
                        <Sparkles className="w-3.5 h-3.5" />
                        AI Draft Suggestion — Manager Edit Required
                      </span>
                      <button
                        id="btn-generate-ai-draft"
                        type="button"
                        disabled={aiDraftMutation.isPending}
                        onClick={() => aiDraftMutation.mutate(activeReview.id)}
                        className="btn-secondary text-xs py-1 px-2.5"
                      >
                        {aiDraftMutation.isPending ? 'Generating...' : activeReview.ai_draft_summary ? 'Regenerate Draft' : 'Generate AI Draft'}
                      </button>
                    </div>

                    {activeReview.ai_draft_summary ? (
                      <>
                        <p id="ai-draft-text" className="text-xs text-slate-800 leading-relaxed bg-white p-3 rounded border border-slate-200">
                          {activeReview.ai_draft_summary}
                        </p>
                        {activeReview.ai_draft_reasoning && (
                          <div className="text-[11px] text-slate-600 space-y-1">
                            <div>
                              <strong>Visible Reasoning:</strong> {activeReview.ai_draft_reasoning.reasoning}
                            </div>
                            <div className="flex flex-wrap gap-2 pt-1 font-mono text-[10px] text-slate-500">
                              <span>Provider: {activeReview.ai_draft_reasoning.provider}</span>
                              <span>· Protected attributes used: No</span>
                            </div>
                          </div>
                        )}
                        <button
                          id="btn-copy-ai-draft"
                          type="button"
                          onClick={() => setManagerSummary(activeReview.ai_draft_summary || '')}
                          className="btn-secondary text-xs py-1"
                        >
                          <Copy className="w-3.5 h-3.5" />
                          Copy Draft to Editor (Then Edit)
                        </button>
                      </>
                    ) : (
                      <p className="text-xs text-slate-600">
                        Click <strong>Generate AI Draft</strong> to synthesize authorized OKRs, feedback, self-assessment,
                        and shared 1:1 notes into a starting draft.
                      </p>
                    )}
                  </div>
                </div>

                {/* Right Column: Human Manager Final Summary & Approval Gate */}
                <div className="space-y-4">
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label htmlFor="manager-final-summary" className="text-xs font-semibold text-slate-800">
                        Manager Final Summary (Human Authored / Edited)
                      </label>
                      {isUneditedCopy && (
                        <span className="text-[11px] font-medium text-amber-700">
                          Must edit AI text before approval
                        </span>
                      )}
                    </div>
                    <textarea
                      id="manager-final-summary"
                      rows={6}
                      className="input-field text-xs leading-relaxed"
                      placeholder="Write or refine your final human assessment here (minimum 20 characters; cannot be an unedited copy of the AI draft)..."
                      value={managerSummary}
                      onChange={(e) => setManagerSummary(e.target.value)}
                      disabled={activeReview.status === 'shared_with_employee' || activeReview.status === 'acknowledged'}
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-4 items-center">
                    <div>
                      <label htmlFor="manager-rating-select" className="block text-xs font-medium text-slate-700 mb-1">
                        Performance Rating (1–5)
                      </label>
                      <select
                        id="manager-rating-select"
                        className="input-field text-xs"
                        value={rating}
                        onChange={(e) => setRating(Number(e.target.value))}
                        disabled={activeReview.status === 'shared_with_employee' || activeReview.status === 'acknowledged'}
                      >
                        <option value={5}>5 — Exceptional Impact</option>
                        <option value={4}>4 — Exceeds Expectations</option>
                        <option value={3}>3 — Meets Expectations</option>
                        <option value={2}>2 — Developing</option>
                        <option value={1}>1 — Needs Improvement</option>
                      </select>
                    </div>
                    <label className="flex items-center gap-2 text-xs text-slate-700 pt-5 cursor-pointer">
                      <input
                        id="manager-promo-checkbox"
                        type="checkbox"
                        checked={promoRec}
                        onChange={(e) => setPromoRec(e.target.checked)}
                        disabled={activeReview.status === 'shared_with_employee' || activeReview.status === 'acknowledged'}
                      />
                      <span>Recommend for Promotion (Human Decision)</span>
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                    {activeReview.status !== 'shared_with_employee' && activeReview.status !== 'acknowledged' && (
                      <>
                        <button
                          id="btn-save-manager-edit"
                          type="button"
                          disabled={managerSummary.trim().length < 20 || managerEditMutation.isPending}
                          onClick={() => managerEditMutation.mutate(activeReview.id)}
                          className="btn-secondary text-xs"
                        >
                          Save Manager Edit
                        </button>
                        <button
                          id="btn-approve-review"
                          type="button"
                          disabled={approveMutation.isPending}
                          onClick={() => approveMutation.mutate(activeReview.id)}
                          className="btn-primary text-xs"
                        >
                          <ShieldCheck className="w-3.5 h-3.5" />
                          Approve Review (Human)
                        </button>
                      </>
                    )}
                    {activeReview.status === 'approved' && (
                      <button
                        id="btn-share-review"
                        type="button"
                        disabled={shareMutation.isPending}
                        onClick={() => shareMutation.mutate(activeReview.id)}
                        className="btn-primary text-xs bg-emerald-700 hover:bg-emerald-800"
                      >
                        <Send className="w-3.5 h-3.5" />
                        Share with Employee
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              /* Subject Employee View */
              <div className="space-y-4">
                <div>
                  <label htmlFor="employee-self-assessment" className="block text-xs font-semibold text-slate-800 mb-1.5">
                    Your Self-Assessment
                  </label>
                  <textarea
                    id="employee-self-assessment"
                    rows={4}
                    className="input-field text-sm"
                    value={selfText}
                    onChange={(e) => setSelfText(e.target.value)}
                    disabled={activeReview.status === 'shared_with_employee' || activeReview.status === 'acknowledged'}
                  />
                  {activeReview.status !== 'shared_with_employee' && activeReview.status !== 'acknowledged' && (
                    <button
                      id="btn-submit-self-assessment"
                      type="button"
                      disabled={selfText.trim().length < 15 || selfSubmitMutation.isPending}
                      onClick={() => selfSubmitMutation.mutate(activeReview.id)}
                      className="btn-primary text-xs mt-2"
                    >
                      Save Self-Assessment
                    </button>
                  )}
                </div>

                {activeReview.manager_final_summary && (
                  <div className="p-5 rounded-lg bg-emerald-50/60 border border-emerald-200 space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-emerald-900 flex items-center gap-1.5">
                        <UserCheck className="w-4 h-4" />
                        Manager Approved Review Summary
                      </span>
                      <span className="font-mono text-xs font-semibold text-emerald-900">
                        Rating: {activeReview.rating} / 5
                      </span>
                    </div>
                    <p id="employee-shared-summary" className="text-sm text-slate-800 leading-relaxed">
                      {activeReview.manager_final_summary}
                    </p>
                    {activeReview.status === 'shared_with_employee' && (
                      <button
                        id="btn-acknowledge-review"
                        type="button"
                        disabled={ackMutation.isPending}
                        onClick={() => ackMutation.mutate(activeReview.id)}
                        className="btn-primary text-xs"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Acknowledge Review
                      </button>
                    )}
                    {activeReview.status === 'acknowledged' && (
                      <div className="text-xs font-medium text-emerald-800">
                        Acknowledged on {activeReview.employee_acknowledged_at ? new Date(activeReview.employee_acknowledged_at).toLocaleString() : ''}.
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
