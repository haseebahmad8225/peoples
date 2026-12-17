import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { CheckCircle2, ShieldAlert, ShieldCheck } from 'lucide-react'
import { apiFetch, type PaginatedAuditLogs } from '../../api/client'
import { ActionBadge, RoleBadge } from '../../components/Badges'

export function AuditLogPage() {
  const [actionFilter, setActionFilter] = useState('')
  const [verifyResult, setVerifyResult] = useState<{
    valid: boolean
    checked_count: number
    broken_at_id: number | null
  } | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['audit-logs', actionFilter],
    queryFn: () => {
      const params = new URLSearchParams({ page_size: '40' })
      if (actionFilter) params.set('action', actionFilter)
      return apiFetch<PaginatedAuditLogs>(`/audit-logs?${params.toString()}`)
    },
  })

  const verifyMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ valid: boolean; checked_count: number; broken_at_id: number | null }>('/audit-logs/verify'),
    onSuccess: setVerifyResult,
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Immutable Audit Log</h1>
          <p className="text-sm text-slate-500 mt-1">
            Append-only, SHA-256 hash-chained log protected by PostgreSQL triggers. Sensitive PII values are redacted.
          </p>
        </div>
        <button
          id="btn-verify-audit-chain"
          type="button"
          onClick={() => verifyMutation.mutate()}
          disabled={verifyMutation.isPending}
          className="btn-primary"
        >
          <ShieldCheck className="w-4 h-4" />
          {verifyMutation.isPending ? 'Verifying chain...' : 'Verify Hash Chain'}
        </button>
      </div>

      {verifyResult && (
        <div
          id="audit-verify-banner"
          className={`flex items-center gap-3 px-4 py-3 rounded-lg border text-sm ${
            verifyResult.valid
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-rose-50 border-rose-200 text-rose-900'
          }`}
        >
          {verifyResult.valid ? <CheckCircle2 className="w-5 h-5 text-emerald-700" /> : <ShieldAlert className="w-5 h-5 text-rose-700" />}
          <span>
            {verifyResult.valid
              ? `Cryptographic integrity verified across all ${verifyResult.checked_count} audit log entries.`
              : `Hash chain break detected at audit entry #${verifyResult.broken_at_id}.`}
          </span>
        </div>
      )}

      <div className="card-surface p-4 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <label htmlFor="audit-action-filter" className="text-xs font-medium text-slate-600 whitespace-nowrap">
            Filter action:
          </label>
          <select
            id="audit-action-filter"
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            className="input-field w-48 py-1.5"
          >
            <option value="">All actions</option>
            <option value="LOGIN">LOGIN</option>
            <option value="READ">READ (PII / Docs)</option>
            <option value="CREATE">CREATE</option>
            <option value="UPDATE">UPDATE</option>
            <option value="DECISION">DECISION (Human)</option>
            <option value="EXPORT">EXPORT (GDPR)</option>
            <option value="DELETE">DELETE / Erasure</option>
            <option value="AI_SUGGEST">AI_SUGGEST</option>
          </select>
        </div>
        <span className="text-xs text-slate-500 whitespace-nowrap">{data ? `${data.total} total events` : ''}</span>
      </div>

      <div className="card-surface overflow-x-auto">
        {isLoading ? (
          <div className="py-10 text-center text-sm text-slate-500">Loading audit events...</div>
        ) : (
          <table className="w-full text-left border-collapse table-auto">
            <thead>
              <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                <th className="py-3 px-3">#</th>
                <th className="py-3 px-3">Timestamp</th>
                <th className="py-3 px-3">Actor</th>
                <th className="py-3 px-3">Action</th>
                <th className="py-3 px-3">Resource</th>
                <th className="py-3 px-3">Redacted Details</th>
                <th className="py-3 px-3">Entry Hash</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E7EC] text-xs">
              {(data?.items || []).map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/70">
                  <td className="py-3 px-3 font-mono text-slate-500">{row.id}</td>
                  <td className="py-3 px-3 text-slate-600 whitespace-nowrap">
                    {new Date(row.occurred_at).toLocaleString()}
                  </td>
                  <td className="py-3 px-3">
                    <RoleBadge role={row.actor_role} />
                  </td>
                  <td className="py-3 px-3">
                    <ActionBadge action={row.action} />
                  </td>
                  <td className="py-3 px-3 font-mono text-slate-700">
                    {row.resource_type}
                    <div className="text-[10px] text-slate-400">{row.resource_id.slice(0, 14)}</div>
                  </td>
                  <td className="py-3 px-3 font-mono text-[11px] text-slate-600 max-w-[180px] truncate" title={JSON.stringify(row.diff_redacted)}>
                    {JSON.stringify(row.diff_redacted)}
                  </td>
                  <td className="py-3 px-3 font-mono text-[11px] text-slate-400 whitespace-nowrap">{row.entry_hash.slice(0, 10)}…</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
