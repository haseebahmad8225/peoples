import { useQuery } from '@tanstack/react-query'
import { Building2, ShieldCheck, ShieldOff, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { apiFetch, type OrgTreeNode, type Team } from '../../api/client'

function TreeNode({ node, depth = 0 }: { node: OrgTreeNode; depth?: number }) {
  return (
    <div className={depth > 0 ? 'ml-6 pl-4 border-l border-slate-200 mt-2.5' : 'mt-2'}>
      <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-lg bg-white border border-slate-200/90 hover:border-slate-300 transition-colors">
        <div>
          <Link to={`/people/${node.id}`} className="text-sm font-semibold text-slate-900 hover:text-[#1E40AF]">
            {node.full_name}
          </Link>
          <div className="text-xs text-slate-500">
            {[node.role_title, node.team_name, node.department_name].filter(Boolean).join(' · ')}
          </div>
        </div>
        {node.reports.length > 0 && (
          <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
            {node.reports.length} direct report{node.reports.length === 1 ? '' : 's'}
          </span>
        )}
      </div>
      {node.reports.map((child) => (
        <TreeNode key={child.id} node={child} depth={depth + 1} />
      ))}
    </div>
  )
}

export function OrgChartPage() {
  const { data: tree, isLoading: treeLoading } = useQuery({
    queryKey: ['org-tree'],
    queryFn: () => apiFetch<{ roots: OrgTreeNode[]; total_employees: number }>('/org/tree'),
  })

  const { data: teams } = useQuery({
    queryKey: ['org-teams'],
    queryFn: () => apiFetch<Team[]>('/org/teams'),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Organization Hierarchy & Teams</h1>
        <p className="text-sm text-slate-500 mt-1">
          Reporting structure and team k-anonymity eligibility (minimum group size of 5 required for analytics).
        </p>
      </div>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-700 uppercase tracking-wider flex items-center gap-2">
          <Building2 className="w-4 h-4 text-[#1E40AF]" />
          Teams & Privacy Aggregation Threshold
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {(teams || []).map((team) => (
            <div key={team.id} className="card-surface p-4 flex flex-col justify-between gap-3">
              <div>
                <div className="text-sm font-semibold text-slate-900">{team.name}</div>
                <div className="text-xs text-slate-500">{team.department_name}</div>
              </div>
              <div className="flex items-center justify-between text-xs pt-2 border-t border-slate-100">
                <span className="inline-flex items-center gap-1 font-medium text-slate-700">
                  <Users className="w-3.5 h-3.5 text-slate-400" />
                  {team.headcount} active
                </span>
                {team.privacy_eligible ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                    <ShieldCheck className="w-3.5 h-3.5" />
                    Eligible (≥ 5)
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-amber-700 font-medium">
                    <ShieldOff className="w-3.5 h-3.5" />
                    Suppressed (&lt; 5)
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="card-surface p-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold text-slate-900">Reporting Tree</h2>
          {tree && <span className="text-xs text-slate-500">{tree.total_employees} active employees</span>}
        </div>
        {treeLoading && <div className="text-sm text-slate-500 py-6">Loading reporting hierarchy...</div>}
        {tree?.roots.map((root) => (
          <TreeNode key={root.id} node={root} />
        ))}
      </section>
    </div>
  )
}
