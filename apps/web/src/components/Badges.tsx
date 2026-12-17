export function StageBadge({ stage }: { stage: string }) {
  const styles: Record<string, string> = {
    candidate: 'bg-amber-50 text-amber-800 border-amber-200',
    employee: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    alumni: 'bg-slate-100 text-slate-700 border-slate-200',
    archived: 'bg-zinc-100 text-zinc-600 border-zinc-200',
  }
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize ${
        styles[stage] || 'bg-slate-100 text-slate-700 border-slate-200'
      }`}
    >
      {stage}
    </span>
  )
}

export function RoleBadge({ role }: { role: string }) {
  const styles: Record<string, string> = {
    admin: 'bg-slate-900 text-white border-slate-900',
    hr: 'bg-blue-50 text-blue-800 border-blue-200',
    manager: 'bg-teal-50 text-teal-800 border-teal-200',
    employee: 'bg-slate-100 text-slate-700 border-slate-200',
    candidate: 'bg-amber-50 text-amber-800 border-amber-200',
  }
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border uppercase tracking-wide ${
        styles[role] || 'bg-slate-100 text-slate-700 border-slate-200'
      }`}
    >
      {role}
    </span>
  )
}

export function ActionBadge({ action }: { action: string }) {
  const styles: Record<string, string> = {
    CREATE: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    UPDATE: 'bg-blue-50 text-blue-800 border-blue-200',
    READ: 'bg-slate-100 text-slate-700 border-slate-200',
    DELETE: 'bg-rose-50 text-rose-800 border-rose-200',
    EXPORT: 'bg-amber-50 text-amber-800 border-amber-200',
    DECISION: 'bg-indigo-50 text-indigo-800 border-indigo-200',
    AI_SUGGEST: 'bg-cyan-50 text-cyan-800 border-cyan-200',
    LOGIN: 'bg-slate-100 text-slate-600 border-slate-200',
    LOGOUT: 'bg-slate-100 text-slate-600 border-slate-200',
  }
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded font-mono text-[11px] font-medium border ${
        styles[action] || 'bg-slate-100 text-slate-700 border-slate-200'
      }`}
    >
      {action}
    </span>
  )
}
