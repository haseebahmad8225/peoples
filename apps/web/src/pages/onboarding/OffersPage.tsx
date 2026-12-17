import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, FileSignature, Plus, Send, ShieldCheck, UserCheck } from 'lucide-react'
import {
  apiFetch,
  ApiError,
  type Department,
  type OfferItem,
  type PaginatedPeople,
  type RoleItem,
  type Team,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const OFFER_STATUS_STYLES: Record<string, string> = {
  draft: 'bg-slate-100 text-slate-700 border-slate-200',
  approved: 'bg-blue-50 text-blue-800 border-blue-200',
  sent: 'bg-amber-50 text-amber-800 border-amber-200',
  signed: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  hired: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  declined: 'bg-rose-50 text-rose-800 border-rose-200',
}

export function OffersPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const [showCreate, setShowCreate] = useState(false)
  const [signingOffer, setSigningOffer] = useState<OfferItem | null>(null)
  const [confirmOffer, setConfirmOffer] = useState<OfferItem | null>(null)
  const [typedName, setTypedName] = useState('')
  const [acceptedTerms, setAcceptedTerms] = useState(false)
  const [decisionReason, setDecisionReason] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)

  const [draftForm, setDraftForm] = useState({
    person_id: '',
    role_id: '',
    department_id: '',
    team_id: '',
    base_salary: '155000',
    start_date: new Date(Date.now() + 21 * 86400_000).toISOString().slice(0, 10),
  })

  const { data: offers, isLoading } = useQuery({
    queryKey: ['offers'],
    queryFn: () => apiFetch<OfferItem[]>('/offers'),
  })

  const { data: candidates } = useQuery({
    queryKey: ['people-candidates'],
    queryFn: () => apiFetch<PaginatedPeople>('/people?lifecycle_stage=candidate&page_size=50'),
    enabled: isHrAdmin && showCreate,
  })
  const { data: roles } = useQuery({
    queryKey: ['org-roles'],
    queryFn: () => apiFetch<RoleItem[]>('/org/roles'),
    enabled: isHrAdmin && showCreate,
  })
  const { data: departments } = useQuery({
    queryKey: ['org-departments'],
    queryFn: () => apiFetch<Department[]>('/org/departments'),
    enabled: isHrAdmin && showCreate,
  })
  const { data: teams } = useQuery({
    queryKey: ['org-teams'],
    queryFn: () => apiFetch<Team[]>('/org/teams'),
    enabled: isHrAdmin && showCreate,
  })

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['offers'] })
    queryClient.invalidateQueries({ queryKey: ['people'] })
    queryClient.invalidateQueries({ queryKey: ['onboarding-tasks'] })
  }

  const createOfferMutation = useMutation({
    mutationFn: () =>
      apiFetch<OfferItem>('/offers', {
        method: 'POST',
        body: JSON.stringify({
          person_id: draftForm.person_id,
          role_id: draftForm.role_id,
          department_id: draftForm.department_id,
          team_id: draftForm.team_id || null,
          compensation: { currency: 'USD', base_salary: Number(draftForm.base_salary) || 150000, bonus_target_pct: 10 },
          start_date: draftForm.start_date,
        }),
      }),
    onSuccess: () => {
      invalidateAll()
      setShowCreate(false)
      setActionError(null)
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.message : 'Failed to create offer'),
  })

  const approveMutation = useMutation({
    mutationFn: (offerId: string) => apiFetch<OfferItem>(`/offers/${offerId}/approve`, { method: 'POST' }),
    onSuccess: invalidateAll,
  })

  const sendMutation = useMutation({
    mutationFn: (offerId: string) => apiFetch<OfferItem>(`/offers/${offerId}/send`, { method: 'POST' }),
    onSuccess: invalidateAll,
  })

  const signMutation = useMutation({
    mutationFn: (offerId: string) =>
      apiFetch<OfferItem>(`/offers/${offerId}/sign`, {
        method: 'POST',
        body: JSON.stringify({ typed_full_name: typedName, accepted_terms: acceptedTerms }),
      }),
    onSuccess: () => {
      invalidateAll()
      setSigningOffer(null)
      setTypedName('')
      setAcceptedTerms(false)
      setActionError(null)
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.message : 'E-signature failed'),
  })

  const confirmHireMutation = useMutation({
    mutationFn: (offerId: string) =>
      apiFetch<OfferItem>(`/offers/${offerId}/confirm-hire`, {
        method: 'POST',
        body: JSON.stringify({ decision_reason: decisionReason }),
      }),
    onSuccess: () => {
      invalidateAll()
      setConfirmOffer(null)
      setDecisionReason('')
      setActionError(null)
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.message : 'Hire confirmation failed'),
  })

  const formatComp = (comp: OfferItem['compensation']) => {
    if (!comp?.base_salary) return '—'
    return `${comp.currency || 'USD'} $${comp.base_salary.toLocaleString()}${
      comp.bonus_target_pct ? ` · ${comp.bonus_target_pct}% bonus` : ''
    }`
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Offers & E-Signature</h1>
          <p className="text-sm text-slate-500 mt-1">
            End-to-end offer approval, auditable SHA-256 e-signature, and human-confirmed Candidate → Employee transition.
          </p>
        </div>
        {isHrAdmin && (
          <button id="btn-create-offer" type="button" onClick={() => setShowCreate(true)} className="btn-primary">
            <Plus className="w-4 h-4" />
            Draft Offer
          </button>
        )}
      </div>

      {isLoading ? (
        <div className="py-10 text-center text-sm text-slate-500">Loading offers...</div>
      ) : (offers || []).length === 0 ? (
        <div className="card-surface p-10 text-center text-sm text-slate-500">
          No offers found within your role scope.
        </div>
      ) : (
        <div className="space-y-4">
          {(offers || []).map((offer) => (
            <div key={offer.id} className="card-surface p-5 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2.5">
                    <h2 className="text-base font-semibold text-slate-900">{offer.person_name}</h2>
                    <span
                      className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize ${
                        OFFER_STATUS_STYLES[offer.status] || 'bg-slate-100 text-slate-700 border-slate-200'
                      }`}
                    >
                      {offer.status}
                    </span>
                  </div>
                  <p className="text-sm text-slate-600 mt-1">
                    {offer.role_title} · {[offer.team_name, offer.department_name].filter(Boolean).join(' · ')}
                  </p>
                  <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500 mt-2">
                    <span>
                      Compensation: <strong className="text-slate-800">{formatComp(offer.compensation)}</strong>
                    </span>
                    <span>
                      Start Date: <strong className="text-slate-800">{offer.start_date}</strong>
                    </span>
                    {offer.manager_name && (
                      <span>
                        Manager: <strong className="text-slate-800">{offer.manager_name}</strong>
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {isHrAdmin && offer.status === 'draft' && (
                    <button
                      type="button"
                      onClick={() => approveMutation.mutate(offer.id)}
                      disabled={approveMutation.isPending}
                      className="btn-secondary text-xs"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5 text-blue-700" />
                      Approve Draft
                    </button>
                  )}
                  {isHrAdmin && offer.status === 'approved' && (
                    <button
                      type="button"
                      onClick={() => sendMutation.mutate(offer.id)}
                      disabled={sendMutation.isPending}
                      className="btn-primary text-xs"
                    >
                      <Send className="w-3.5 h-3.5" />
                      Send Offer Letter
                    </button>
                  )}
                  {offer.status === 'sent' && user?.person_id === offer.person_id && (
                    <button
                      id="btn-open-esign"
                      type="button"
                      onClick={() => {
                        setSigningOffer(offer)
                        setTypedName(offer.person_name)
                        setAcceptedTerms(false)
                        setActionError(null)
                      }}
                      className="btn-primary text-xs"
                    >
                      <FileSignature className="w-3.5 h-3.5" />
                      Review & E-Sign Offer
                    </button>
                  )}
                  {isHrAdmin && offer.status === 'signed' && (
                    <button
                      id="btn-open-confirm-hire"
                      type="button"
                      onClick={() => {
                        setConfirmOffer(offer)
                        setDecisionReason('')
                        setActionError(null)
                      }}
                      className="btn-primary text-xs"
                    >
                      <UserCheck className="w-3.5 h-3.5" />
                      Confirm Hire & Spawn Onboarding
                    </button>
                  )}
                </div>
              </div>

              {offer.signature_payload && (
                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="flex items-center gap-2 text-slate-700">
                    <ShieldCheck className="w-4 h-4 text-emerald-700 shrink-0" />
                    <span>
                      E-signed by <strong>{offer.signature_payload.typed_full_name}</strong> on{' '}
                      {offer.signature_payload.signed_at
                        ? new Date(offer.signature_payload.signed_at).toLocaleString()
                        : ''}
                    </span>
                  </div>
                  {offer.signature_payload.document_sha256 && (
                    <span className="font-mono text-[11px] text-slate-500">
                      SHA-256: {offer.signature_payload.document_sha256.slice(0, 16)}…
                    </span>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Candidate E-Signature Modal */}
      {signingOffer && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-xl w-full p-6 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold text-slate-900">Electronic Offer Signature</h2>
              {signingOffer.offer_letter_sha256 && (
                <span className="font-mono text-[11px] text-slate-500">
                  Digest: {signingOffer.offer_letter_sha256.slice(0, 14)}…
                </span>
              )}
            </div>
            {signingOffer.offer_letter_preview && (
              <pre className="p-4 max-h-48 overflow-y-auto rounded-lg bg-slate-50 border border-slate-200 font-mono text-xs text-slate-800 whitespace-pre-wrap leading-relaxed">
                {signingOffer.offer_letter_preview}
              </pre>
            )}
            {actionError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{actionError}</div>}
            <div>
              <label htmlFor="esign-typed-name" className="block text-xs font-medium text-slate-700 mb-1">
                Type your full legal name to sign
              </label>
              <input
                id="esign-typed-name"
                className="input-field"
                value={typedName}
                onChange={(e) => setTypedName(e.target.value)}
                placeholder="Full legal name"
              />
            </div>
            <label className="flex items-start gap-2.5 text-xs text-slate-700 cursor-pointer">
              <input
                id="esign-accept-checkbox"
                type="checkbox"
                checked={acceptedTerms}
                onChange={(e) => setAcceptedTerms(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                I accept the compensation, start date, and terms above and consent to binding electronic signature
                recorded with timestamp, IP address, and SHA-256 document hash.
              </span>
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setSigningOffer(null)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-submit-esign"
                type="button"
                disabled={!acceptedTerms || typedName.trim().length < 2 || signMutation.isPending}
                onClick={() => signMutation.mutate(signingOffer.id)}
                className="btn-primary"
              >
                <FileSignature className="w-4 h-4" />
                {signMutation.isPending ? 'Recording signature...' : 'Sign & Accept Offer'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Human HR Confirm Hire Modal */}
      {confirmOffer && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Confirm Hire & Activate Employee</h2>
            <p className="text-xs text-slate-600">
              Human HR confirmation transitions <strong>{confirmOffer.person_name}</strong> from{' '}
              <strong>Candidate → Employee</strong>, upgrades their role access, and automatically spawns role-templated
              onboarding tasks and mandatory compliance items.
            </p>
            {actionError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{actionError}</div>}
            <div>
              <label htmlFor="confirm-hire-reason" className="block text-xs font-medium text-slate-700 mb-1">
                HR Verification Note (Audited)
              </label>
              <textarea
                id="confirm-hire-reason"
                rows={3}
                className="input-field"
                value={decisionReason}
                onChange={(e) => setDecisionReason(e.target.value)}
                placeholder="e.g., E-signature verified; start date confirmed with Engineering Manager."
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setConfirmOffer(null)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-submit-confirm-hire"
                type="button"
                disabled={decisionReason.trim().length < 5 || confirmHireMutation.isPending}
                onClick={() => confirmHireMutation.mutate(confirmOffer.id)}
                className="btn-primary"
              >
                {confirmHireMutation.isPending ? 'Confirming...' : 'Confirm Hire'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Draft Offer Modal (HR/Admin) */}
      {showCreate && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-3.5">
            <h2 className="text-lg font-semibold text-slate-900">Draft New Offer</h2>
            {actionError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{actionError}</div>}
            <select
              id="offer-candidate-select"
              className="input-field"
              value={draftForm.person_id}
              onChange={(e) => setDraftForm({ ...draftForm, person_id: e.target.value })}
            >
              <option value="">Select Candidate...</option>
              {(candidates?.items || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.full_name}
                </option>
              ))}
            </select>
            <select
              id="offer-role-select"
              className="input-field"
              value={draftForm.role_id}
              onChange={(e) => setDraftForm({ ...draftForm, role_id: e.target.value })}
            >
              <option value="">Select Role...</option>
              {(roles || []).map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title} ({r.level})
                </option>
              ))}
            </select>
            <select
              id="offer-dept-select"
              className="input-field"
              value={draftForm.department_id}
              onChange={(e) => setDraftForm({ ...draftForm, department_id: e.target.value })}
            >
              <option value="">Select Department...</option>
              {(departments || []).map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
            <select
              id="offer-team-select"
              className="input-field"
              value={draftForm.team_id}
              onChange={(e) => setDraftForm({ ...draftForm, team_id: e.target.value })}
            >
              <option value="">Select Team (optional)...</option>
              {(teams || []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Base Salary (USD)</label>
                <input
                  id="offer-salary-input"
                  type="number"
                  className="input-field"
                  value={draftForm.base_salary}
                  onChange={(e) => setDraftForm({ ...draftForm, base_salary: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Start Date</label>
                <input
                  id="offer-start-date"
                  type="date"
                  className="input-field"
                  value={draftForm.start_date}
                  onChange={(e) => setDraftForm({ ...draftForm, start_date: e.target.value })}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowCreate(false)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-save-draft-offer"
                type="button"
                disabled={!draftForm.person_id || !draftForm.role_id || !draftForm.department_id || createOfferMutation.isPending}
                onClick={() => createOfferMutation.mutate()}
                className="btn-primary"
              >
                Create Draft Offer
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
