import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Save, Target } from 'lucide-react'
import { apiFetch, type GoalItem, type KeyResultItem } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const GOAL_STATUS_STYLES: Record<string, string> = {
  active: 'bg-blue-50 text-blue-800 border-blue-200',
  completed: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  at_risk: 'bg-amber-50 text-amber-800 border-amber-200',
  draft: 'bg-slate-100 text-slate-700 border-slate-200',
  cancelled: 'bg-zinc-100 text-zinc-600 border-zinc-200',
}

export function GoalsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [showCreate, setShowCreate] = useState(false)
  const [krEdits, setKrEdits] = useState<Record<string, KeyResultItem[]>>({})

  const [newGoal, setNewGoal] = useState({
    title: '',
    description: '',
    due_date: '2026-12-31',
    kr1Title: '',
    kr1Target: '100',
    kr1Unit: '%',
  })

  const { data: goals, isLoading } = useQuery({
    queryKey: ['performance-goals'],
    queryFn: () => apiFetch<GoalItem[]>('/performance/goals'),
  })

  const createGoalMutation = useMutation({
    mutationFn: () =>
      apiFetch<GoalItem>('/performance/goals', {
        method: 'POST',
        body: JSON.stringify({
          title: newGoal.title,
          description: newGoal.description || null,
          due_date: newGoal.due_date || null,
          key_results: newGoal.kr1Title
            ? [{ title: newGoal.kr1Title, target: Number(newGoal.kr1Target) || 100, current: 0, unit: newGoal.kr1Unit || '%' }]
            : [],
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['performance-goals'] })
      setShowCreate(false)
      setNewGoal({ title: '', description: '', due_date: '2026-12-31', kr1Title: '', kr1Target: '100', kr1Unit: '%' })
    },
  })

  const updateGoalMutation = useMutation({
    mutationFn: ({ goalId, keyResults }: { goalId: string; keyResults: KeyResultItem[] }) =>
      apiFetch<GoalItem>(`/performance/goals/${goalId}`, {
        method: 'PATCH',
        body: JSON.stringify({ key_results: keyResults }),
      }),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ['performance-goals'] })
      setKrEdits((prev) => {
        const next = { ...prev }
        delete next[vars.goalId]
        return next
      })
    },
  })

  const getWorkingKrs = (goal: GoalItem) => krEdits[goal.id] || goal.key_results

  const handleKrChange = (goal: GoalItem, krId: string, newCurrent: number) => {
    const currentList = getWorkingKrs(goal).map((kr) =>
      kr.id === krId ? { ...kr, current: Math.max(0, newCurrent) } : kr,
    )
    setKrEdits((prev) => ({ ...prev, [goal.id]: currentList }))
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Goals & OKRs</h1>
          <p className="text-sm text-slate-500 mt-1">
            Track individual and team objectives with measurable key results and automatic progress rollups.
          </p>
        </div>
        <button id="btn-new-goal" type="button" onClick={() => setShowCreate(true)} className="btn-primary">
          <Plus className="w-4 h-4" />
          New Goal / OKR
        </button>
      </div>

      {isLoading ? (
        <div className="py-10 text-center text-sm text-slate-500">Loading goals...</div>
      ) : (
        <div className="space-y-4">
          {(goals || []).map((goal) => {
            const workingKrs = getWorkingKrs(goal)
            const hasUnsaved = Boolean(krEdits[goal.id])
            const canEdit =
              user?.system_role === 'admin' ||
              user?.system_role === 'hr' ||
              user?.system_role === 'manager' ||
              goal.owner_person_id === user?.person_id

            return (
              <section key={goal.id} className="card-surface p-6 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2.5">
                      <Target className="w-4 h-4 text-[#1E40AF] shrink-0" />
                      <h2 className="text-base font-semibold text-slate-900">{goal.title}</h2>
                      <span
                        className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize ${
                          GOAL_STATUS_STYLES[goal.status] || 'bg-slate-100 text-slate-700 border-slate-200'
                        }`}
                      >
                        {goal.status.replace(/_/g, ' ')}
                      </span>
                    </div>
                    {goal.description && <p className="text-xs text-slate-600">{goal.description}</p>}
                    <div className="text-xs text-slate-500">
                      Owner: <strong className="text-slate-700">{goal.owner_name}</strong>
                      {goal.team_name ? ` · ${goal.team_name}` : ''}
                      {goal.due_date ? ` · Due ${goal.due_date}` : ''}
                    </div>
                  </div>

                  <div className="text-right min-w-[120px]">
                    <div className="font-mono text-lg font-semibold text-slate-900">{goal.progress_pct}%</div>
                    <div className="w-32 h-2 rounded-full bg-slate-100 overflow-hidden mt-1 ml-auto">
                      <div className="h-full bg-[#1E40AF] transition-all" style={{ width: `${goal.progress_pct}%` }} />
                    </div>
                  </div>
                </div>

                {workingKrs.length > 0 && (
                  <div className="space-y-2.5 pt-2 border-t border-slate-100">
                    {workingKrs.map((kr) => (
                      <div
                        key={kr.id}
                        className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-lg bg-slate-50 border border-slate-200/80 text-xs"
                      >
                        <span className="font-medium text-slate-800 flex-1 min-w-[200px]">{kr.title}</span>
                        <div className="flex items-center gap-2">
                          {canEdit ? (
                            <input
                              type="number"
                              min={0}
                              max={kr.target}
                              value={kr.current}
                              onChange={(e) => handleKrChange(goal, kr.id, Number(e.target.value))}
                              className="input-field w-20 py-1 text-xs font-mono text-right"
                              aria-label={`Progress for ${kr.title}`}
                            />
                          ) : (
                            <span className="font-mono font-semibold text-slate-800">{kr.current}</span>
                          )}
                          <span className="font-mono text-slate-500">
                            / {kr.target} {kr.unit}
                          </span>
                        </div>
                      </div>
                    ))}
                    {hasUnsaved && (
                      <div className="flex justify-end pt-1">
                        <button
                          type="button"
                          disabled={updateGoalMutation.isPending}
                          onClick={() => updateGoalMutation.mutate({ goalId: goal.id, keyResults: workingKrs })}
                          className="btn-primary text-xs py-1.5"
                        >
                          <Save className="w-3.5 h-3.5" />
                          Save Progress Update
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </section>
            )
          })}
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Create Goal / OKR</h2>
            <input
              id="goal-title-input"
              className="input-field"
              placeholder="Objective title"
              value={newGoal.title}
              onChange={(e) => setNewGoal({ ...newGoal, title: e.target.value })}
            />
            <textarea
              id="goal-desc-input"
              rows={2}
              className="input-field"
              placeholder="Objective description (optional)"
              value={newGoal.description}
              onChange={(e) => setNewGoal({ ...newGoal, description: e.target.value })}
            />
            <div className="space-y-2 p-3 rounded-lg bg-slate-50 border border-slate-200">
              <div className="text-xs font-semibold text-slate-700">Primary Key Result</div>
              <input
                id="goal-kr-title"
                className="input-field"
                placeholder="e.g., Achieve 99.9% uptime across API endpoints"
                value={newGoal.kr1Title}
                onChange={(e) => setNewGoal({ ...newGoal, kr1Title: e.target.value })}
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  id="goal-kr-target"
                  type="number"
                  className="input-field"
                  placeholder="Target (e.g. 100)"
                  value={newGoal.kr1Target}
                  onChange={(e) => setNewGoal({ ...newGoal, kr1Target: e.target.value })}
                />
                <input
                  id="goal-kr-unit"
                  className="input-field"
                  placeholder="Unit (%, docs, PRs)"
                  value={newGoal.kr1Unit}
                  onChange={(e) => setNewGoal({ ...newGoal, kr1Unit: e.target.value })}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setShowCreate(false)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-save-goal"
                type="button"
                disabled={newGoal.title.trim().length < 3 || createGoalMutation.isPending}
                onClick={() => createGoalMutation.mutate()}
                className="btn-primary"
              >
                Create Goal
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
