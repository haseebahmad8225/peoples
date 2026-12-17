import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, CheckCircle2, Lock, Send, ShieldOff } from 'lucide-react'
import {
  apiFetch,
  ApiError,
  type PulseSurveyItem,
  type PulseSurveyResults,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

export function PulseSurveysPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const canViewResults =
    user?.system_role === 'admin' || user?.system_role === 'hr' || user?.system_role === 'manager'

  const [answersBySurvey, setAnswersBySurvey] = useState<Record<string, Record<string, number>>>({})
  const [selectedResultsId, setSelectedResultsId] = useState<string | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)

  const { data: surveys, isLoading } = useQuery({
    queryKey: ['pulse-surveys'],
    queryFn: () => apiFetch<PulseSurveyItem[]>('/retention/surveys'),
  })

  const activeResultsSurveyId = selectedResultsId || (canViewResults && surveys && surveys[0]?.id) || null

  const { data: results } = useQuery({
    queryKey: ['pulse-results', activeResultsSurveyId],
    queryFn: () => apiFetch<PulseSurveyResults>(`/retention/surveys/${activeResultsSurveyId}/results`),
    enabled: Boolean(canViewResults && activeResultsSurveyId),
  })

  const respondMutation = useMutation({
    mutationFn: ({ surveyId, answers }: { surveyId: string; answers: Record<string, number> }) =>
      apiFetch(`/retention/surveys/${surveyId}/respond`, {
        method: 'POST',
        body: JSON.stringify({ answers }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['pulse-surveys'] })
      queryClient.invalidateQueries({ queryKey: ['pulse-results'] })
      setSubmitError(null)
    },
    onError: (err) => setSubmitError(err instanceof ApiError ? err.message : 'Submission failed'),
  })

  const getAnswers = (survey: PulseSurveyItem) => {
    const existing = answersBySurvey[survey.id]
    if (existing) return existing
    const defaults: Record<string, number> = {}
    survey.questions.forEach((q) => {
      defaults[q.id] = 4
    })
    return defaults
  }

  const setAnswer = (survey: PulseSurveyItem, qid: string, val: number) => {
    setAnswersBySurvey((prev) => ({
      ...prev,
      [survey.id]: { ...getAnswers(survey), [qid]: val },
    }))
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Anonymous Pulse Surveys</h1>
        <p className="text-sm text-slate-500 mt-1">
          Collect team sentiment safely with HMAC deduplication (zero personal IDs stored) and k-anonymity suppression.
        </p>
      </div>

      <div className="flex items-center gap-2.5 px-4 py-3 rounded-lg bg-[#EFF4FF] border border-[#BFDBFE] text-xs text-[#1E3A8A]">
        <Lock className="w-4 h-4 shrink-0" />
        <span>
          <strong>Anonymous by design:</strong> Responses store only a keyed HMAC deduplication hash — never your Person
          ID. Team scores remain strictly suppressed until at least <strong>5 responses</strong> are received.
        </span>
      </div>

      {submitError && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">{submitError}</div>
      )}

      {isLoading ? (
        <div className="py-10 text-center text-sm text-slate-500">Loading pulse surveys...</div>
      ) : (
        <div className="space-y-5">
          {(surveys || []).map((survey) => {
            const currentAnswers = getAnswers(survey)
            return (
              <section key={survey.id} className="card-surface p-6 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <Activity className="w-4 h-4 text-[#1E40AF]" />
                      <h2 className="text-base font-semibold text-slate-900">{survey.title}</h2>
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-800 border border-emerald-200 capitalize">
                        {survey.status}
                      </span>
                    </div>
                    {survey.description && <p className="text-xs text-slate-500 mt-1">{survey.description}</p>}
                  </div>
                  <div className="text-right text-xs text-slate-500">
                    <div>
                      Total responses: <strong className="text-slate-800">{survey.total_responses}</strong>
                    </div>
                    <div className="font-mono text-[11px]">Min group size: {survey.min_group_size}</div>
                  </div>
                </div>

                {survey.caller_has_responded ? (
                  <div
                    id="pulse-submitted-banner"
                    className="p-4 rounded-lg bg-emerald-50 border border-emerald-200 flex items-center gap-2.5 text-xs text-emerald-900"
                  >
                    <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                    <span>
                      Your anonymous response has been recorded (verified via one-way HMAC hash; identity is not linked
                      to your answers).
                    </span>
                  </div>
                ) : (
                  <div className="space-y-3.5">
                    {survey.questions.map((q) => (
                      <div
                        key={q.id}
                        className="p-4 rounded-lg bg-slate-50 border border-slate-200/80 flex flex-wrap items-center justify-between gap-4"
                      >
                        <span className="text-sm text-slate-800 flex-1 min-w-[240px]">{q.text}</span>
                        <div className="flex items-center gap-1.5">
                          {[1, 2, 3, 4, 5].map((score) => (
                            <button
                              key={score}
                              type="button"
                              data-pulse-q={`${q.id}-${score}`}
                              onClick={() => setAnswer(survey, q.id, score)}
                              className={`w-8 h-8 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                                currentAnswers[q.id] === score
                                  ? 'bg-[#1E40AF] text-white border-[#1E40AF]'
                                  : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-100'
                              }`}
                            >
                              {score}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                    <div className="flex justify-end">
                      <button
                        id="btn-submit-pulse"
                        type="button"
                        disabled={respondMutation.isPending}
                        onClick={() => respondMutation.mutate({ surveyId: survey.id, answers: currentAnswers })}
                        className="btn-primary"
                      >
                        <Send className="w-4 h-4" />
                        {respondMutation.isPending ? 'Submitting...' : 'Submit Anonymous Response'}
                      </button>
                    </div>
                  </div>
                )}

                {canViewResults && (
                  <div className="pt-2 border-t border-slate-100 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                        Aggregated Team Results (Min Group Size {survey.min_group_size})
                      </h3>
                      {activeResultsSurveyId !== survey.id && (
                        <button
                          type="button"
                          onClick={() => setSelectedResultsId(survey.id)}
                          className="btn-secondary text-xs py-1"
                        >
                          Load Team Results
                        </button>
                      )}
                    </div>

                    {results && results.survey_id === survey.id && (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                        {results.teams.map((tr) =>
                          tr.suppressed ? (
                            <div
                              key={tr.team_id}
                              data-pulse-suppressed={tr.team_name}
                              className="p-4 rounded-lg bg-amber-50/60 border border-amber-200 flex items-start gap-2.5 text-xs"
                            >
                              <ShieldOff className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                              <div>
                                <div className="font-semibold text-slate-900">
                                  {tr.team_name} ({tr.response_count} response{tr.response_count === 1 ? '' : 's'})
                                </div>
                                <div className="text-amber-900 mt-0.5">{tr.suppression_reason}</div>
                              </div>
                            </div>
                          ) : (
                            <div
                              key={tr.team_id}
                              data-pulse-eligible={tr.team_name}
                              className="p-4 rounded-lg bg-white border border-slate-200 space-y-2 text-xs"
                            >
                              <div className="flex items-center justify-between">
                                <span className="font-semibold text-slate-900">{tr.team_name}</span>
                                <span className="font-mono text-slate-600">{tr.response_count} responses</span>
                              </div>
                              <div className="flex items-center gap-3">
                                <div className="flex-1 h-2 rounded-full bg-slate-100 overflow-hidden">
                                  <div
                                    className="h-full bg-[#1E40AF]"
                                    style={{ width: `${Math.round((tr.avg_sentiment || 0) * 100)}%` }}
                                  />
                                </div>
                                <span className="font-mono font-semibold text-slate-900">
                                  {Math.round((tr.avg_sentiment || 0) * 100)}% sentiment
                                </span>
                              </div>
                            </div>
                          ),
                        )}
                      </div>
                    )}
                  </div>
                )}
              </section>
            )
          })}
        </div>
      )}
    </div>
  )
}
