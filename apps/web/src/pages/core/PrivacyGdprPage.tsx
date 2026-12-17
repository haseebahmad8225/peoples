import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Download, Shield, Trash2 } from 'lucide-react'
import { apiDownload, apiFetch, type PrivacyRequestItem, type RetentionPolicy } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

export function PrivacyGdprPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [notes, setNotes] = useState('')
  const [sweepMsg, setSweepMsg] = useState<string | null>(null)

  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'
  const isAdmin = user?.system_role === 'admin'

  const { data: requests } = useQuery({
    queryKey: ['privacy-requests'],
    queryFn: () => apiFetch<PrivacyRequestItem[]>('/privacy/requests'),
  })

  const { data: policies } = useQuery({
    queryKey: ['retention-policies'],
    queryFn: () => apiFetch<RetentionPolicy[]>('/privacy/retention-policies'),
    enabled: isHrAdmin,
  })

  const createRequestMutation = useMutation({
    mutationFn: (requestType: 'export' | 'delete') =>
      apiFetch<PrivacyRequestItem>('/privacy/requests', {
        method: 'POST',
        body: JSON.stringify({ request_type: requestType, notes: notes || undefined }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['privacy-requests'] })
      setNotes('')
    },
  })

  const approveMutation = useMutation({
    mutationFn: (id: string) => apiFetch<PrivacyRequestItem>(`/privacy/requests/${id}/approve`, { method: 'POST' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['privacy-requests'] })
      queryClient.invalidateQueries({ queryKey: ['people'] })
    },
  })

  const sweepMutation = useMutation({
    mutationFn: () => apiFetch<{ anonymized_people: number; purged_docs: number }>('/privacy/retention/run', { method: 'POST' }),
    onSuccess: (res) => {
      setSweepMsg(`Retention sweep complete: ${res.anonymized_people} people anonymized, ${res.purged_docs} expired documents purged.`)
    },
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Privacy, GDPR & Data Retention</h1>
        <p className="text-sm text-slate-500 mt-1">
          Submit GDPR data export or erasure requests, and govern automated retention schedules.
        </p>
      </div>

      <section className="card-surface p-6 space-y-4">
        <div className="flex items-center gap-2">
          <Shield className="w-4 h-4 text-[#1E40AF]" />
          <h2 className="text-base font-semibold text-slate-900">Your Data Subject Rights (GDPR)</h2>
        </div>
        <p className="text-xs text-slate-600">
          Request a complete machine-readable export of all records held about you, or request cryptographic erasure
          (anonymizes personal PII while preserving immutable audit integrity).
        </p>
        <div className="flex flex-wrap gap-3 items-center">
          <input
            id="privacy-notes-input"
            className="input-field max-w-md"
            placeholder="Optional request note..."
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          <button
            id="btn-request-gdpr-export"
            type="button"
            disabled={createRequestMutation.isPending}
            onClick={() => createRequestMutation.mutate('export')}
            className="btn-primary"
          >
            <Download className="w-4 h-4" />
            Request Data Export
          </button>
          <button
            id="btn-request-gdpr-delete"
            type="button"
            disabled={createRequestMutation.isPending}
            onClick={() => createRequestMutation.mutate('delete')}
            className="btn-secondary text-rose-700 border-rose-200 hover:bg-rose-50"
          >
            <Trash2 className="w-4 h-4" />
            Request Erasure
          </button>
        </div>
      </section>

      <section className="card-surface overflow-hidden">
        <div className="px-6 py-4 border-b border-[#E4E7EC]">
          <h2 className="text-base font-semibold text-slate-900">Privacy Requests</h2>
        </div>
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-xs font-semibold text-slate-500 uppercase tracking-wider">
              <th className="py-3 px-4">Subject</th>
              <th className="py-3 px-4">Type</th>
              <th className="py-3 px-4">Status</th>
              <th className="py-3 px-4">Requested</th>
              <th className="py-3 px-4 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E4E7EC] text-sm">
            {(requests || []).map((req) => (
              <tr key={req.id}>
                <td className="py-3.5 px-4 font-medium text-slate-900">{req.person_name || req.person_id.slice(0, 8)}</td>
                <td className="py-3.5 px-4 uppercase font-mono text-xs">{req.request_type}</td>
                <td className="py-3.5 px-4">
                  <span
                    className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium capitalize ${
                      req.status === 'completed'
                        ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                        : 'bg-amber-50 text-amber-800 border border-amber-200'
                    }`}
                  >
                    {req.status}
                  </span>
                </td>
                <td className="py-3.5 px-4 text-xs text-slate-500">{new Date(req.created_at).toLocaleString()}</td>
                <td className="py-3.5 px-4 text-right space-x-2">
                  {isHrAdmin && req.status === 'pending' && (
                    <button
                      type="button"
                      onClick={() => approveMutation.mutate(req.id)}
                      className="btn-primary text-xs py-1 px-3"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Approve & Fulfill
                    </button>
                  )}
                  {req.status === 'completed' && req.request_type === 'export' && (
                    <button
                      type="button"
                      onClick={() => apiDownload(`/privacy/requests/${req.id}/download`, `gdpr-export-${req.id.slice(0, 8)}.json`)}
                      className="btn-secondary text-xs py-1 px-3"
                    >
                      <Download className="w-3.5 h-3.5" />
                      Download JSON
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {(requests || []).length === 0 && (
              <tr>
                <td colSpan={5} className="py-8 text-center text-sm text-slate-500">
                  No privacy requests submitted yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>

      {isHrAdmin && (
        <section className="card-surface p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Automated Data Retention Rules</h2>
              <p className="text-xs text-slate-500">Enforced nightly by Celery Beat or manually by Admin.</p>
            </div>
            {isAdmin && (
              <button
                id="btn-run-retention-sweep"
                type="button"
                onClick={() => sweepMutation.mutate()}
                disabled={sweepMutation.isPending}
                className="btn-secondary text-xs"
              >
                Run Retention Sweep Now
              </button>
            )}
          </div>
          {sweepMsg && (
            <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">{sweepMsg}</div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {(policies || []).map((pol) => (
              <div key={pol.id} className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                <div className="text-xs font-mono uppercase text-slate-500">{pol.entity_type}</div>
                <div className="text-sm font-semibold text-slate-900 capitalize">{pol.lifecycle_stage} records</div>
                <div className="text-xs text-slate-600">
                  Retain <strong>{pol.retention_days} days</strong>, then <span className="font-mono">{pol.action}</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
