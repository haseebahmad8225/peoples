import {
  Activity,
  Award,
  BadgeCheck,
  BarChart3,
  Briefcase,
  ClipboardCheck,
  FileSignature,
  FileText,
  GitBranch,
  Kanban,
  Lock,
  LogOut,
  MessageSquareHeart,
  MessageSquareQuote,
  ShieldCheck,
  Target,
  Users,
} from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { RoleBadge } from './Badges'
import { WatermarkFooter } from './WatermarkFooter'

export function Layout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  if (!user) return null

  const isHrAdmin = user.system_role === 'admin' || user.system_role === 'hr'
  const isManagerOrUp = isHrAdmin || user.system_role === 'manager'
  const isCandidate = user.system_role === 'candidate'

  const sections = [
    {
      label: 'Core Platform',
      items: [
        { to: '/people', label: isCandidate ? 'My Profile' : 'People Directory', icon: Users, visible: true },
        { to: '/org', label: 'Org Hierarchy', icon: GitBranch, visible: !isCandidate },
        { to: '/documents', label: 'Document Vault', icon: FileText, visible: true },
      ],
    },
    {
      label: 'Hiring',
      items: [
        { to: '/hiring/jobs', label: 'Job Board', icon: Briefcase, visible: true },
        { to: '/hiring/pipeline', label: 'ATS Kanban', icon: Kanban, visible: !isCandidate },
      ],
    },
    {
      label: 'Onboarding & Admin',
      items: [
        { to: '/offers', label: isCandidate ? 'My Offer & E-Sign' : 'Offers & E-Sign', icon: FileSignature, visible: true },
        { to: '/onboarding', label: 'Checklists', icon: ClipboardCheck, visible: !isCandidate },
        { to: '/compliance', label: 'Compliance & Alerts', icon: BadgeCheck, visible: !isCandidate },
        { to: '/policy-qa', label: 'HR Policy Q&A', icon: MessageSquareQuote, visible: !isCandidate },
      ],
    },
    {
      label: 'Performance',
      items: [
        { to: '/performance/goals', label: 'Goals & OKRs', icon: Target, visible: !isCandidate },
        { to: '/performance/feedback', label: 'Feedback & 1:1s', icon: MessageSquareHeart, visible: !isCandidate },
        { to: '/performance/reviews', label: 'Review Cycles', icon: Award, visible: !isCandidate },
      ],
    },
    {
      label: 'Retention',
      items: [
        { to: '/retention/surveys', label: 'Pulse Surveys', icon: Activity, visible: !isCandidate },
        { to: '/retention/dashboard', label: 'Attrition & Insights', icon: BarChart3, visible: isManagerOrUp },
      ],
    },
    {
      label: 'Governance',
      items: [
        { to: '/audit', label: 'Immutable Audit Log', icon: ShieldCheck, visible: isHrAdmin },
        { to: '/privacy', label: 'Privacy & GDPR', icon: Lock, visible: true },
      ],
    },
  ]

  const handleLogout = async () => {
    await logout()
    navigate('/login')
  }

  return (
    <div className="min-h-screen flex bg-[#F8F9FB]">
      <aside className="w-64 shrink-0 sticky top-0 h-screen overflow-y-auto bg-white border-r border-[#E4E7EC] flex flex-col justify-between">
        <div>
          <div className="px-6 py-5 border-b border-[#E4E7EC]">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-[#1E40AF] text-white flex items-center justify-center font-semibold text-sm">
                P
              </div>
              <div>
                <div className="text-[15px] font-semibold tracking-tight text-slate-900 leading-none">PeopleOS</div>
                <div className="text-[11px] text-slate-500 mt-1">HR Platform</div>
              </div>
            </div>
          </div>

          <nav className="p-3 space-y-5" aria-label="Main navigation">
            {sections.map((section) => {
              const visibleItems = section.items.filter((i) => i.visible)
              if (visibleItems.length === 0) return null
              return (
                <div key={section.label} className="space-y-1">
                  <div className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                    {section.label}
                  </div>
                  {visibleItems.map((item) => {
                    const Icon = item.icon
                    return (
                      <NavLink
                        key={item.to}
                        to={item.to}
                        id={`nav-${item.to.replace(/^\//, '').replace(/\//g, '-')}`}
                        className={({ isActive }) =>
                          `flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                            isActive
                              ? 'bg-[#EFF4FF] text-[#1E40AF]'
                              : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                          }`
                        }
                      >
                        <Icon className="w-4 h-4 shrink-0" />
                        <span>{item.label}</span>
                      </NavLink>
                    )
                  })}
                </div>
              )
            })}
          </nav>
        </div>

        <div className="p-4 border-t border-[#E4E7EC]">
          <div className="flex items-start justify-between gap-2 mb-3">
            <div className="min-w-0">
              <div className="text-sm font-medium text-slate-900 truncate">
                {user.first_name} {user.last_name}
              </div>
              <div className="text-xs text-slate-500 truncate">{user.email}</div>
            </div>
            <RoleBadge role={user.system_role} />
          </div>
          <button
            id="btn-logout"
            type="button"
            onClick={handleLogout}
            className="btn-secondary w-full justify-center text-xs py-1.5"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign out
          </button>
        </div>
      </aside>

      <main className="flex-1 min-w-0 flex flex-col justify-between">
        <div className="max-w-6xl w-full mx-auto px-8 py-8">
          <Outlet />
        </div>
        <WatermarkFooter />
      </main>
    </div>
  )
}
