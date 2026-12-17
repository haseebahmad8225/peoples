import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Plus, Search, ShieldAlert, User } from 'lucide-react'
import { apiFetch, type PaginatedPeople, type Person } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { StageBadge } from '../../components/Badges'

export function PeopleDirectoryPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [stage, setStage] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [newPerson, setNewPerson] = useState({
    first_name: '',
    last_name: '',
    work_email: '',
    lifecycle_stage: 'candidate',
    personal_email: '',
    phone: '',
  })

  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const { data, isLoading, error } = useQuery({
    queryKey: ['people', search, stage],
    queryFn: () => {
      const params = new URLSearchParams()
      if (search) params.set('search', search)
      if (stage) params.set('lifecycle_stage', stage)
      params.set('page_size', '50')
      return apiFetch<PaginatedPeople>(`/people?${params.toString()}`)
    },
  })

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch<Person>('/people', {
        method: 'POST',
        body: JSON.stringify({
          first_name: newPerson.first_name,
          last_name: newPerson.last_name,
          work_email: newPerson.work_email || null,
          lifecycle_stage: newPerson.lifecycle_stage,
          sensitive: {
            personal_email: newPerson.personal_email || null,
            phone: newPerson.phone || null,
          },
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['people'] })
      setShowCreate(false)
      setNewPerson({ first_name: '', last_name: '', work_email: '', lifecycle_stage: 'candidate', personal_email: '', phone: '' })
    },
  })

  const scopeNotice =
    user?.system_role === 'manager'
      ? 'Least-privilege Manager view: displaying only yourself and your reporting hierarchy.'
      : user?.system_role === 'employee'
      ? 'Employee directory view: public directory fields for active colleagues; encrypted PII visible only on your own profile.'
      : user?.system_role === 'candidate'
      ? 'Candidate view: scoped strictly to your own profile.'
      : null

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">People Directory</h1>
          <p className="text-sm text-slate-500 mt-1">
            Unified lifecycle records across Candidates, Active Employees, and Alumni.
          </p>
        </div>
        {isHrAdmin && (
          <button id="btn-add-person" type="button" onClick={() => setShowCreate(true)} className="btn-primary">
            <Plus className="w-4 h-4" />
            Add Person
          </button>
        )}
      </div>

      {scopeNotice && (
        <div
          id="scope-banner"
          className="flex items-center gap-2.5 px-4 py-3 rounded-lg bg-[#EFF4FF] border border-[#BFDBFE] text-sm text-[#1E3A8A]"
        >
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{scopeNotice}</span>
        </div>
      )}

      <div className="card-surface p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            id="people-search-input"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name or work email..."
            className="input-field pl-9"
          />
        </div>
        {user?.system_role !== 'candidate' && (
          <select
            id="people-stage-filter"
            value={stage}
            onChange={(e) => setStage(e.target.value)}
            className="input-field w-44"
          >
            <option value="">All lifecycle stages</option>
            <option value="employee">Employee</option>
            {isHrAdmin && <option value="candidate">Candidate</option>}
            {isHrAdmin && <option value="alumni">Alumni</option>}
          </select>
        )}
        <div className="text-xs font-medium text-slate-500 px-2">
          {data ? `${data.total} visible record${data.total === 1 ? '' : 's'}` : ''}
        </div>
      </div>

      {isLoading && <div className="text-sm text-slate-500 py-8 text-center">Loading people directory...</div>}
      {error && <div className="p-4 rounded-lg bg-rose-50 text-rose-800 text-sm">Failed to load directory.</div>}

      {data && (
        <div className="card-surface overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                <th className="py-3 px-4">Person</th>
                <th className="py-3 px-4">Stage</th>
                <th className="py-3 px-4">Role & Team</th>
                <th className="py-3 px-4">Manager</th>
                <th className="py-3 px-4 text-right">Profile</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E7EC] text-sm">
              {data.items.map((person) => (
                <tr key={person.id} className="hover:bg-slate-50/80 transition-colors">
                  <td className="py-3.5 px-4">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-slate-100 text-slate-700 flex items-center justify-center text-xs font-semibold">
                        {person.first_name[0]}
                        {person.last_name[0]}
                      </div>
                      <div>
                        <div className="font-medium text-slate-900">{person.full_name}</div>
                        <div className="text-xs text-slate-500">{person.work_email || 'No work email'}</div>
                      </div>
                    </div>
                  </td>
                  <td className="py-3.5 px-4">
                    <StageBadge stage={person.lifecycle_stage} />
                  </td>
                  <td className="py-3.5 px-4">
                    <div className="text-slate-900">{person.role_title || '—'}</div>
                    <div className="text-xs text-slate-500">
                      {[person.department_name, person.team_name].filter(Boolean).join(' · ') || 'Unassigned'}
                    </div>
                  </td>
                  <td className="py-3.5 px-4 text-slate-600">{person.manager_name || '—'}</td>
                  <td className="py-3.5 px-4 text-right">
                    <Link
                      to={`/people/${person.id}`}
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1E40AF] hover:underline"
                    >
                      <User className="w-3.5 h-3.5" />
                      Open profile
                    </Link>
                  </td>
                </tr>
              ))}
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-sm text-slate-500">
                    No matching people found within your access scope.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Create Person Record</h2>
            <p className="text-xs text-slate-500">
              Personal contact details are encrypted with AES-256-GCM before persisting to PostgreSQL.
            </p>
            <div className="grid grid-cols-2 gap-3">
              <input
                id="create-first-name"
                className="input-field"
                placeholder="First name"
                value={newPerson.first_name}
                onChange={(e) => setNewPerson({ ...newPerson, first_name: e.target.value })}
              />
              <input
                id="create-last-name"
                className="input-field"
                placeholder="Last name"
                value={newPerson.last_name}
                onChange={(e) => setNewPerson({ ...newPerson, last_name: e.target.value })}
              />
            </div>
            <select
              id="create-stage"
              className="input-field"
              value={newPerson.lifecycle_stage}
              onChange={(e) => setNewPerson({ ...newPerson, lifecycle_stage: e.target.value })}
            >
              <option value="candidate">Candidate</option>
              <option value="employee">Employee</option>
              <option value="alumni">Alumni</option>
            </select>
            <input
              id="create-work-email"
              className="input-field"
              placeholder="Work email (optional for candidates)"
              value={newPerson.work_email}
              onChange={(e) => setNewPerson({ ...newPerson, work_email: e.target.value })}
            />
            <input
              id="create-personal-email"
              className="input-field"
              placeholder="Personal email (encrypted at rest)"
              value={newPerson.personal_email}
              onChange={(e) => setNewPerson({ ...newPerson, personal_email: e.target.value })}
            />
            <input
              id="create-phone"
              className="input-field"
              placeholder="Phone number (encrypted at rest)"
              value={newPerson.phone}
              onChange={(e) => setNewPerson({ ...newPerson, phone: e.target.value })}
            />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowCreate(false)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-confirm-create-person"
                type="button"
                disabled={!newPerson.first_name || !newPerson.last_name || createMutation.isPending}
                onClick={() => createMutation.mutate()}
                className="btn-primary"
              >
                {createMutation.isPending ? 'Saving...' : 'Create Person'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
