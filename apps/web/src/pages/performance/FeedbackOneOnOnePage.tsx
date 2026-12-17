import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, MessageSquareHeart, NotebookPen, Send } from 'lucide-react'
import {
  apiFetch,
  type FeedbackItem,
  type OneOnOneItem,
  type PaginatedPeople,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const CATEGORY_STYLES: Record<string, string> = {
  praise: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  coaching: 'bg-blue-50 text-blue-800 border-blue-200',
  constructive: 'bg-amber-50 text-amber-800 border-amber-200',
}

export function FeedbackOneOnOnePage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'feedback' | 'one_on_ones'>('feedback')

  const [fbForm, setFbForm] = useState({
    to_person_id: '',
    category: 'praise',
    visibility: 'shared_with_recipient',
    content: '',
  })

  const [noteForm, setNoteForm] = useState({
    report_person_id: '',
    meeting_date: new Date().toISOString().slice(0, 10),
    agenda: '',
    shared_notes: '',
    manager_private_notes: '',
  })

  const isManagerOrUp = user?.system_role === 'admin' || user?.system_role === 'hr' || user?.system_role === 'manager'

  const { data: people } = useQuery({
    queryKey: ['people-for-perf'],
    queryFn: () => apiFetch<PaginatedPeople>('/people?lifecycle_stage=employee&page_size=50'),
  })

  const { data: feedback } = useQuery({
    queryKey: ['performance-feedback'],
    queryFn: () => apiFetch<FeedbackItem[]>('/performance/feedback'),
  })

  const { data: oneOnOnes } = useQuery({
    queryKey: ['performance-1on1s'],
    queryFn: () => apiFetch<OneOnOneItem[]>('/performance/one-on-ones'),
  })

  const sendFeedbackMutation = useMutation({
    mutationFn: () =>
      apiFetch<FeedbackItem>('/performance/feedback', {
        method: 'POST',
        body: JSON.stringify(fbForm),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['performance-feedback'] })
      setFbForm({ ...fbForm, content: '' })
    },
  })

  const createNoteMutation = useMutation({
    mutationFn: () =>
      apiFetch<OneOnOneItem>('/performance/one-on-ones', {
        method: 'POST',
        body: JSON.stringify({
          report_person_id: noteForm.report_person_id || null,
          meeting_date: noteForm.meeting_date,
          agenda_items: noteForm.agenda
            .split('\n')
            .map((s) => s.trim())
            .filter(Boolean),
          shared_notes: noteForm.shared_notes || null,
          manager_private_notes: isManagerOrUp ? noteForm.manager_private_notes || null : null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['performance-1on1s'] })
      setNoteForm({
        ...noteForm,
        agenda: '',
        shared_notes: '',
        manager_private_notes: '',
      })
    },
  })

  const handleFeedbackSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (fbForm.to_person_id && fbForm.content.trim().length >= 5) {
      sendFeedbackMutation.mutate()
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Continuous Feedback & 1:1 Notes</h1>
          <p className="text-sm text-slate-500 mt-1">
            Scoped peer/manager feedback and 1:1 workspaces with AES-256-GCM encrypted manager private notes.
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          <button
            id="tab-continuous-feedback"
            type="button"
            onClick={() => setTab('feedback')}
            className={`px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer flex items-center gap-1.5 ${
              tab === 'feedback' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <MessageSquareHeart className="w-3.5 h-3.5" />
            Continuous Feedback
          </button>
          <button
            id="tab-one-on-ones"
            type="button"
            onClick={() => setTab('one_on_ones')}
            className={`px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer flex items-center gap-1.5 ${
              tab === 'one_on_ones' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <NotebookPen className="w-3.5 h-3.5" />
            1:1 Notes
          </button>
        </div>
      </div>

      {tab === 'feedback' && (
        <div className="space-y-6">
          <form onSubmit={handleFeedbackSubmit} className="card-surface p-5 space-y-3.5">
            <h2 className="text-sm font-semibold text-slate-900">Share Continuous Feedback</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <select
                id="fb-recipient-select"
                className="input-field"
                value={fbForm.to_person_id}
                onChange={(e) => setFbForm({ ...fbForm, to_person_id: e.target.value })}
                required
              >
                <option value="">Select colleague...</option>
                {(people?.items || [])
                  .filter((p) => p.id !== user?.person_id)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.full_name} ({p.role_title || 'Employee'})
                    </option>
                  ))}
              </select>
              <select
                id="fb-category-select"
                className="input-field"
                value={fbForm.category}
                onChange={(e) => setFbForm({ ...fbForm, category: e.target.value })}
              >
                <option value="praise">Praise</option>
                <option value="coaching">Coaching</option>
                <option value="constructive">Constructive</option>
              </select>
              <select
                id="fb-visibility-select"
                className="input-field"
                value={fbForm.visibility}
                onChange={(e) => setFbForm({ ...fbForm, visibility: e.target.value })}
              >
                <option value="shared_with_recipient">Shared with recipient & manager</option>
                <option value="public_team">Public to team</option>
                <option value="private_to_manager">Private to manager only</option>
              </select>
            </div>
            <div className="flex gap-3">
              <input
                id="fb-content-input"
                className="input-field flex-1"
                placeholder="Write specific, actionable feedback grounded in work outcomes..."
                value={fbForm.content}
                onChange={(e) => setFbForm({ ...fbForm, content: e.target.value })}
                required
                minLength={5}
              />
              <button
                id="btn-submit-feedback"
                type="submit"
                disabled={sendFeedbackMutation.isPending}
                className="btn-primary whitespace-nowrap"
              >
                <Send className="w-4 h-4" />
                Post Feedback
              </button>
            </div>
          </form>

          <div className="space-y-3">
            {(feedback || []).map((fb) => (
              <article key={fb.id} className="card-surface p-5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-900">{fb.from_person_name}</span>
                    <span className="text-slate-400">→</span>
                    <span className="font-semibold text-slate-900">{fb.to_person_name}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full border font-medium capitalize ${
                        CATEGORY_STYLES[fb.category] || 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {fb.category}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-mono text-[11px]">
                      {fb.visibility.replace(/_/g, ' ')}
                    </span>
                  </div>
                  <span className="text-slate-400">{new Date(fb.created_at).toLocaleDateString()}</span>
                </div>
                <p className="text-sm text-slate-800 leading-relaxed">{fb.content}</p>
                {fb.linked_goal_title && (
                  <div className="text-xs text-[#1E40AF]">Linked OKR: {fb.linked_goal_title}</div>
                )}
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === 'one_on_ones' && (
        <div className="space-y-6">
          <div className="card-surface p-5 space-y-3.5">
            <h2 className="text-sm font-semibold text-slate-900">Record 1:1 Meeting Note</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {isManagerOrUp && (
                <select
                  id="oneonone-report-select"
                  className="input-field"
                  value={noteForm.report_person_id}
                  onChange={(e) => setNoteForm({ ...noteForm, report_person_id: e.target.value })}
                >
                  <option value="">Select report (or leave blank for own 1:1)...</option>
                  {(people?.items || [])
                    .filter((p) => p.id !== user?.person_id)
                    .map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.full_name}
                      </option>
                    ))}
                </select>
              )}
              <input
                id="oneonone-date-input"
                type="date"
                className="input-field"
                value={noteForm.meeting_date}
                onChange={(e) => setNoteForm({ ...noteForm, meeting_date: e.target.value })}
              />
            </div>
            <textarea
              id="oneonone-shared-notes"
              rows={2}
              className="input-field"
              placeholder="Shared notes (visible to both manager and report)..."
              value={noteForm.shared_notes}
              onChange={(e) => setNoteForm({ ...noteForm, shared_notes: e.target.value })}
            />
            {isManagerOrUp && (
              <textarea
                id="oneonone-private-notes"
                rows={2}
                className="input-field border-amber-300 bg-amber-50/30"
                placeholder="Manager private notes (AES-256-GCM encrypted at rest — strictly hidden from employee)..."
                value={noteForm.manager_private_notes}
                onChange={(e) => setNoteForm({ ...noteForm, manager_private_notes: e.target.value })}
              />
            )}
            <div className="flex justify-end">
              <button
                id="btn-save-oneonone"
                type="button"
                disabled={createNoteMutation.isPending}
                onClick={() => createNoteMutation.mutate()}
                className="btn-primary text-xs"
              >
                Save 1:1 Note
              </button>
            </div>
          </div>

          <div className="space-y-4">
            {(oneOnOnes || []).map((note) => (
              <article key={note.id} className="card-surface p-6 space-y-4">
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      {note.manager_name} & {note.report_name}
                    </h3>
                    <div className="text-xs text-slate-500">Meeting Date: {note.meeting_date}</div>
                  </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className="space-y-2.5">
                    <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Shared Agenda & Notes
                    </div>
                    {note.agenda_items.length > 0 && (
                      <ul className="list-disc pl-5 text-xs text-slate-700 space-y-1">
                        {note.agenda_items.map((item, idx) => (
                          <li key={idx}>{item}</li>
                        ))}
                      </ul>
                    )}
                    <p className="text-sm text-slate-800 leading-relaxed">{note.shared_notes || 'No shared notes recorded.'}</p>
                  </div>

                  <div className="space-y-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                      <Lock className="w-3.5 h-3.5 text-amber-700" />
                      Manager Private Notes (AES-256-GCM)
                    </div>
                    {note.can_view_private_notes ? (
                      <div
                        id={`private-note-${note.id}`}
                        className="p-3.5 rounded-lg bg-amber-50/70 border border-amber-200 text-xs text-amber-950 leading-relaxed"
                      >
                        {note.manager_private_notes || 'No private manager notes recorded for this session.'}
                      </div>
                    ) : (
                      <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-500">
                        Encrypted and restricted strictly to the authoring manager.
                      </div>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
