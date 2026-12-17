import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ClipboardCheck, FileUp, Layers } from 'lucide-react'
import {
  apiFetch,
  ApiError,
  type ChecklistTemplate,
  type DocumentItem,
  type OnboardingTask,
  type OnboardingTasksResponse,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

export function OnboardingChecklistsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const [tab, setTab] = useState<'tasks' | 'templates'>('tasks')
  const [docTask, setDocTask] = useState<OnboardingTask | null>(null)
  const [selectedDocId, setSelectedDocId] = useState('')
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [taskError, setTaskError] = useState<string | null>(null)

  const { data: tasksData, isLoading } = useQuery({
    queryKey: ['onboarding-tasks'],
    queryFn: () => apiFetch<OnboardingTasksResponse>('/onboarding/tasks'),
  })

  const { data: templates } = useQuery({
    queryKey: ['onboarding-templates'],
    queryFn: () => apiFetch<ChecklistTemplate[]>('/onboarding/templates'),
    enabled: isHrAdmin && tab === 'templates',
  })

  const { data: docs } = useQuery({
    queryKey: ['documents'],
    queryFn: () => apiFetch<DocumentItem[]>('/documents'),
    enabled: Boolean(docTask),
  })

  const completeTaskMutation = useMutation({
    mutationFn: async ({ taskId, linkedDocId, file, category }: { taskId: string; linkedDocId?: string; file?: File | null; category?: string | null }) => {
      let finalDocId = linkedDocId || null
      if (file && !finalDocId) {
        const form = new FormData()
        form.append('file', file)
        form.append('title', file.name)
        form.append('category', category || 'id_document')
        const uploaded = await apiFetch<DocumentItem>('/documents', { method: 'POST', body: form })
        finalDocId = uploaded.id
      }
      return apiFetch<OnboardingTask>(`/onboarding/tasks/${taskId}/complete`, {
        method: 'POST',
        body: JSON.stringify({ linked_document_id: finalDocId }),
      })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['onboarding-tasks'] })
      queryClient.invalidateQueries({ queryKey: ['documents'] })
      setDocTask(null)
      setSelectedDocId('')
      setUploadFile(null)
      setTaskError(null)
    },
    onError: (err) => setTaskError(err instanceof ApiError ? err.message : 'Unable to complete task'),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Onboarding Checklists</h1>
          <p className="text-sm text-slate-500 mt-1">
            Role-templated onboarding tasks and encrypted document collection across new hires.
          </p>
        </div>

        {isHrAdmin && (
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
            <button
              id="tab-onboarding-tasks"
              type="button"
              onClick={() => setTab('tasks')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer ${
                tab === 'tasks' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Active Tasks
            </button>
            <button
              id="tab-onboarding-templates"
              type="button"
              onClick={() => setTab('templates')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer ${
                tab === 'templates' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Role Templates
            </button>
          </div>
        )}
      </div>

      {tab === 'tasks' && (
        <>
          {tasksData && (
            <div className="card-surface p-5 space-y-2.5">
              <div className="flex items-center justify-between text-sm">
                <span className="font-medium text-slate-800 flex items-center gap-2">
                  <ClipboardCheck className="w-4 h-4 text-[#1E40AF]" />
                  Checklist Progress
                </span>
                <span className="font-mono text-xs text-slate-600">
                  {tasksData.completed} / {tasksData.total} completed ({tasksData.progress_pct}%)
                </span>
              </div>
              <div className="w-full h-2 rounded-full bg-slate-100 overflow-hidden">
                <div
                  className="h-full bg-[#1E40AF] transition-all duration-300"
                  style={{ width: `${tasksData.progress_pct}%` }}
                />
              </div>
            </div>
          )}

          {taskError && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">{taskError}</div>}

          <div className="card-surface overflow-hidden">
            {isLoading ? (
              <div className="py-10 text-center text-sm text-slate-500">Loading onboarding tasks...</div>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    <th className="py-3 px-4">Task</th>
                    <th className="py-3 px-4">Employee</th>
                    <th className="py-3 px-4">Owner</th>
                    <th className="py-3 px-4">Due</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E4E7EC] text-sm">
                  {(tasksData?.items || []).map((task) => (
                    <tr key={task.id} className="hover:bg-slate-50/70">
                      <td className="py-3.5 px-4">
                        <div className="font-medium text-slate-900">{task.title}</div>
                        {task.description && <div className="text-xs text-slate-500 mt-0.5">{task.description}</div>}
                        {task.required_document_category && (
                          <div className="text-[11px] text-[#1E40AF] font-medium mt-1">
                            Requires document: {task.required_document_category.replace(/_/g, ' ')}
                            {task.linked_document_title ? ` (${task.linked_document_title})` : ''}
                          </div>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-slate-700 whitespace-nowrap">{task.person_name}</td>
                      <td className="py-3.5 px-4 uppercase font-mono text-xs text-slate-500 whitespace-nowrap">{task.assignee_role}</td>
                      <td className="py-3.5 px-4 text-xs text-slate-600 whitespace-nowrap">{task.due_date || '—'}</td>
                      <td className="py-3.5 px-4">
                        <span
                          className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize whitespace-nowrap ${
                            task.status === 'completed'
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : 'bg-amber-50 text-amber-800 border-amber-200'
                          }`}
                        >
                          {task.status}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-right whitespace-nowrap">
                        {task.status !== 'completed' && (
                          <button
                            type="button"
                            onClick={() => {
                              if (task.required_document_category) {
                                setDocTask(task)
                                setTaskError(null)
                              } else {
                                completeTaskMutation.mutate({ taskId: task.id })
                              }
                            }}
                            disabled={completeTaskMutation.isPending}
                            className="btn-secondary text-xs py-1 px-2.5 whitespace-nowrap"
                          >
                            {task.required_document_category ? (
                              <>
                                <FileUp className="w-3.5 h-3.5" />
                                Attach & Complete
                              </>
                            ) : (
                              <>
                                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-700" />
                                Mark Complete
                              </>
                            )}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {(tasksData?.items || []).length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-10 text-center text-sm text-slate-500">
                        No onboarding tasks assigned yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}

      {tab === 'templates' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {(templates || []).map((tpl) => (
            <div key={tpl.id} className="card-surface p-6 space-y-4">
              <div className="flex items-start justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <Layers className="w-4 h-4 text-[#1E40AF]" />
                    <h2 className="text-base font-semibold text-slate-900">{tpl.name}</h2>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    {tpl.is_default ? 'Company-wide default fallback template' : 'Role / Department-scoped template'}
                  </p>
                </div>
                <span className="text-xs font-mono text-slate-500">{tpl.items.length} steps</span>
              </div>
              <ol className="divide-y divide-slate-100 text-sm">
                {tpl.items.map((item, idx) => (
                  <li key={item.id} className="py-2.5 flex items-start justify-between gap-3">
                    <div>
                      <div className="font-medium text-slate-800">
                        {idx + 1}. {item.title}
                      </div>
                      {item.required_document_category && (
                        <div className="text-[11px] text-[#1E40AF] mt-0.5">
                          Document required: {item.required_document_category.replace(/_/g, ' ')}
                        </div>
                      )}
                    </div>
                    <span className="text-[11px] font-mono text-slate-500 whitespace-nowrap">
                      Day +{item.due_offset_days} · {item.assignee_role}
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      )}

      {/* Document Collection Modal */}
      {docTask && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Attach Required Document</h2>
            <p className="text-xs text-slate-600">
              Task <strong>{docTask.title}</strong> requires an encrypted{' '}
              <code>{docTask.required_document_category}</code> document.
            </p>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Upload new document</label>
              <input
                id="task-doc-upload"
                type="file"
                className="input-field text-xs py-1.5"
                onChange={(e) => {
                  setUploadFile(e.target.files?.[0] || null)
                  setSelectedDocId('')
                }}
              />
            </div>
            {(docs || []).length > 0 && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Or link an existing Vault document</label>
                <select
                  id="task-doc-select"
                  className="input-field"
                  value={selectedDocId}
                  onChange={(e) => {
                    setSelectedDocId(e.target.value)
                    setUploadFile(null)
                  }}
                >
                  <option value="">Select existing document...</option>
                  {(docs || []).map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.title} ({d.category})
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setDocTask(null)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-confirm-doc-task"
                type="button"
                disabled={(!uploadFile && !selectedDocId) || completeTaskMutation.isPending}
                onClick={() =>
                  completeTaskMutation.mutate({
                    taskId: docTask.id,
                    linkedDocId: selectedDocId || undefined,
                    file: uploadFile,
                    category: docTask.required_document_category,
                  })
                }
                className="btn-primary"
              >
                Complete Task
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
