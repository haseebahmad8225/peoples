import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Award, CheckCircle2, RefreshCw } from 'lucide-react'
import { apiFetch, type ComplianceRecordItem } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const STATUS_STYLES: Record<string, string> = {
  acknowledged: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  certified: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  pending: 'bg-slate-100 text-slate-700 border-slate-200',
  expiring_soon: 'bg-amber-50 text-amber-800 border-amber-200',
  expired: 'bg-rose-50 text-rose-800 border-rose-200',
}

export function CompliancePage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const [certRecord, setCertRecord] = useState<ComplianceRecordItem | null>(null)
  const [issuedAt, setIssuedAt] = useState(new Date().toISOString().slice(0, 10))
  const [expiresAt, setExpiresAt] = useState(new Date(Date.now() + 365 * 86400_000).toISOString().slice(0, 10))
  const [scanSummary, setScanSummary] = useState<string | null>(null)

  const { data: records, isLoading } = useQuery({
    queryKey: ['compliance-records'],
    queryFn: () => apiFetch<ComplianceRecordItem[]>('/compliance/records'),
  })

  const { data: alerts } = useQuery({
    queryKey: ['compliance-alerts'],
    queryFn: () => apiFetch<ComplianceRecordItem[]>('/compliance/alerts'),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['compliance-records'] })
    queryClient.invalidateQueries({ queryKey: ['compliance-alerts'] })
  }

  const ackMutation = useMutation({
    mutationFn: (id: string) => apiFetch<ComplianceRecordItem>(`/compliance/records/${id}/acknowledge`, { method: 'POST' }),
    onSuccess: invalidate,
  })

  const certMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<ComplianceRecordItem>(`/compliance/records/${id}/certify`, {
        method: 'POST',
        body: JSON.stringify({ issued_at: issuedAt, expires_at: expiresAt }),
      }),
    onSuccess: () => {
      invalidate()
      setCertRecord(null)
    },
  })

  const scanMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ scanned: number; expired: number; expiring_soon: number }>('/compliance/scan-expiry', {
        method: 'POST',
      }),
    onSuccess: (res) => {
      invalidate()
      setScanSummary(`Scanned ${res.scanned} records: ${res.expired} expired, ${res.expiring_soon} expiring within 30 days.`)
    },
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Compliance Tracking & Expiry Alerts</h1>
          <p className="text-sm text-slate-500 mt-1">
            Policy acknowledgments, certifications, and automated 30-day expiration monitoring.
          </p>
        </div>
        {isHrAdmin && (
          <button
            id="btn-scan-compliance"
            type="button"
            onClick={() => scanMutation.mutate()}
            disabled={scanMutation.isPending}
            className="btn-secondary text-xs"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Run Expiry Scan
          </button>
        )}
      </div>

      {scanSummary && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">{scanSummary}</div>
      )}

      {(alerts || []).length > 0 && (
        <section id="compliance-alerts-panel" className="card-surface p-5 border-amber-200 bg-amber-50/50 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
            <AlertTriangle className="w-4 h-4 text-amber-700" />
            Active Expiry Alerts ({alerts!.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {alerts!.map((al) => (
              <div
                key={al.id}
                className="p-3 rounded-lg bg-white border border-amber-200/80 flex items-center justify-between gap-3 text-xs"
              >
                <div>
                  <div className="font-semibold text-slate-900">
                    {al.person_name} — {al.item_title}
                  </div>
                  <div className="text-slate-600 mt-0.5">
                    {al.status === 'expired'
                      ? `Expired ${Math.abs(al.days_until_expiry || 0)} day(s) ago (${al.expires_at})`
                      : `Expires in ${al.days_until_expiry} day(s) (${al.expires_at})`}
                  </div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full font-medium border whitespace-nowrap ${
                    STATUS_STYLES[al.status]
                  }`}
                >
                  {al.status === 'expired' ? 'Expired' : 'Expiring Soon'}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="card-surface overflow-hidden">
        {isLoading ? (
          <div className="py-10 text-center text-sm text-slate-500">Loading compliance records...</div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                <th className="py-3 px-4">Person</th>
                <th className="py-3 px-4">Requirement</th>
                <th className="py-3 px-4">Type</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Expires</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E7EC] text-sm">
              {(records || []).map((rec) => {
                const canAct = isHrAdmin || rec.person_id === user?.person_id
                return (
                  <tr key={rec.id} className="hover:bg-slate-50/70">
                    <td className="py-3.5 px-4 font-medium text-slate-900">{rec.person_name}</td>
                    <td className="py-3.5 px-4">
                      <div className="text-slate-900">{rec.item_title}</div>
                      <div className="font-mono text-[11px] text-slate-400">{rec.item_code}</div>
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-600 capitalize">
                      {rec.item_type.replace(/_/g, ' ')}
                    </td>
                    <td className="py-3.5 px-4">
                      <span
                        className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                          STATUS_STYLES[rec.status] || 'bg-slate-100 text-slate-700 border-slate-200'
                        }`}
                      >
                        {rec.status.replace(/_/g, ' ')}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-600 whitespace-nowrap">{rec.expires_at || '—'}</td>
                    <td className="py-3.5 px-4 text-right whitespace-nowrap">
                      {canAct && rec.item_type === 'policy_acknowledgment' && rec.status !== 'acknowledged' && (
                        <button
                          type="button"
                          onClick={() => ackMutation.mutate(rec.id)}
                          disabled={ackMutation.isPending}
                          className="btn-primary text-xs py-1 px-2.5 whitespace-nowrap"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Acknowledge
                        </button>
                      )}
                      {canAct && rec.item_type === 'certification' && (
                        <button
                          type="button"
                          onClick={() => setCertRecord(rec)}
                          className="btn-secondary text-xs py-1 px-2.5 whitespace-nowrap"
                        >
                          <Award className="w-3.5 h-3.5 text-[#1E40AF]" />
                          {rec.status === 'pending' ? 'Record Cert' : 'Renew Cert'}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>

      {certRecord && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Record / Renew Certification</h2>
            <p className="text-xs text-slate-600">
              {certRecord.person_name} — <strong>{certRecord.item_title}</strong>
            </p>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Issued Date</label>
                <input
                  id="cert-issued-at"
                  type="date"
                  className="input-field"
                  value={issuedAt}
                  onChange={(e) => setIssuedAt(e.target.value)}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Expiry Date</label>
                <input
                  id="cert-expires-at"
                  type="date"
                  className="input-field"
                  value={expiresAt}
                  onChange={(e) => setExpiresAt(e.target.value)}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setCertRecord(null)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-save-cert"
                type="button"
                disabled={certMutation.isPending}
                onClick={() => certMutation.mutate(certRecord.id)}
                className="btn-primary"
              >
                Save Certification
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
