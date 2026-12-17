import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Briefcase, Kanban, MapPin, Plus, Send } from 'lucide-react'
import {
  apiFetch,
  ApiError,
  type ApplicationItem,
  type Department,
  type JobPostingItem,
  type RoleItem,
} from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

export function JobBoardPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const canCreate = user?.system_role === 'admin' || user?.system_role === 'hr' || user?.system_role === 'manager'
  const isCandidate = user?.system_role === 'candidate'

  const [showCreate, setShowCreate] = useState(false)
  const [applyJob, setApplyJob] = useState<JobPostingItem | null>(null)
  const [resumeText, setResumeText] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)

  const [jobForm, setJobForm] = useState({
    role_id: '',
    department_id: '',
    title: '',
    description: '',
    required_skills: 'Python, FastAPI, PostgreSQL',
    location: 'San Francisco / Hybrid',
    salary_band_min: '150000',
    salary_band_max: '190000',
  })

  const { data: jobs, isLoading } = useQuery({
    queryKey: ['hiring-jobs'],
    queryFn: () => apiFetch<JobPostingItem[]>('/hiring/jobs'),
  })

  const { data: myApps } = useQuery({
    queryKey: ['my-applications'],
    queryFn: () => apiFetch<ApplicationItem[]>('/hiring/my-applications'),
    enabled: isCandidate,
  })

  const { data: roles } = useQuery({
    queryKey: ['org-roles'],
    queryFn: () => apiFetch<RoleItem[]>('/org/roles'),
    enabled: canCreate && showCreate,
  })

  const { data: departments } = useQuery({
    queryKey: ['org-departments'],
    queryFn: () => apiFetch<Department[]>('/org/departments'),
    enabled: canCreate && showCreate,
  })

  const createJobMutation = useMutation({
    mutationFn: () =>
      apiFetch<JobPostingItem>('/hiring/jobs', {
        method: 'POST',
        body: JSON.stringify({
          role_id: jobForm.role_id,
          department_id: jobForm.department_id,
          title: jobForm.title,
          description: jobForm.description,
          required_skills: jobForm.required_skills
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
          location: jobForm.location,
          salary_band_min: Number(jobForm.salary_band_min) || null,
          salary_band_max: Number(jobForm.salary_band_max) || null,
          status: 'open',
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['hiring-jobs'] })
      setShowCreate(false)
      setActionError(null)
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.message : 'Failed to create job posting'),
  })

  const applyMutation = useMutation({
    mutationFn: (jobId: string) =>
      apiFetch<ApplicationItem>(`/hiring/jobs/${jobId}/apply`, {
        method: 'POST',
        body: JSON.stringify({ resume_text: resumeText }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['hiring-jobs'] })
      queryClient.invalidateQueries({ queryKey: ['my-applications'] })
      setApplyJob(null)
      setResumeText('')
      setActionError(null)
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.message : 'Application failed'),
  })

  const appliedJobIds = new Set((myApps || []).map((a) => a.job_posting_id))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Job Postings & Open Roles</h1>
          <p className="text-sm text-slate-500 mt-1">
            Resumes are automatically anonymized prior to AI skill matching; humans make every hiring decision.
          </p>
        </div>
        {canCreate && (
          <button id="btn-new-job" type="button" onClick={() => setShowCreate(true)} className="btn-primary">
            <Plus className="w-4 h-4" />
            New Job Posting
          </button>
        )}
      </div>

      {isCandidate && (myApps || []).length > 0 && (
        <section className="card-surface p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-900">My Applications</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(myApps || []).map((app) => (
              <div key={app.id} className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 flex items-center justify-between gap-3 text-xs">
                <div>
                  <div className="font-semibold text-slate-900">{app.job_title}</div>
                  <div className="text-slate-500 mt-0.5">Submitted {new Date(app.created_at).toLocaleDateString()}</div>
                </div>
                <span className="px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-800 border border-blue-200 font-medium capitalize">
                  {app.stage}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {isLoading ? (
        <div className="py-10 text-center text-sm text-slate-500">Loading open job postings...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {(jobs || []).map((job) => (
            <article key={job.id} className="card-surface p-6 flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <Briefcase className="w-4 h-4 text-[#1E40AF] shrink-0" />
                      <h2 className="text-base font-semibold text-slate-900">{job.title}</h2>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 mt-1">
                      <span>{job.department_name}</span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="w-3 h-3" />
                        {job.location}
                      </span>
                      {job.salary_band_min && job.salary_band_max && (
                        <>
                          <span>·</span>
                          <span className="font-mono text-slate-700">
                            ${(job.salary_band_min / 1000).toFixed(0)}k–${(job.salary_band_max / 1000).toFixed(0)}k
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-800 border border-emerald-200 capitalize">
                    {job.status}
                  </span>
                </div>

                <p className="text-xs text-slate-600 leading-relaxed">{job.description}</p>

                <div className="flex flex-wrap gap-1.5">
                  {job.required_skills.map((skill) => (
                    <span key={skill} className="px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-[11px] font-medium">
                      {skill}
                    </span>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between pt-3 border-t border-slate-100 text-xs">
                <span className="text-slate-500">
                  Hiring Manager: <strong className="text-slate-700">{job.hiring_manager_name}</strong>
                  {!isCandidate && ` · ${job.applications_count} applicant${job.applications_count === 1 ? '' : 's'}`}
                </span>

                {isCandidate ? (
                  appliedJobIds.has(job.id) ? (
                    <span className="text-emerald-700 font-medium">Applied</span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        setApplyJob(job)
                        setActionError(null)
                      }}
                      className="btn-primary text-xs py-1.5"
                    >
                      <Send className="w-3.5 h-3.5" />
                      Apply Now
                    </button>
                  )
                ) : (
                  <Link
                    to={`/hiring/pipeline?jobId=${job.id}`}
                    className="btn-secondary text-xs py-1.5 whitespace-nowrap"
                  >
                    <Kanban className="w-3.5 h-3.5 text-[#1E40AF]" />
                    Open Pipeline
                  </Link>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Candidate Apply Modal */}
      {applyJob && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-lg w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900">Apply — {applyJob.title}</h2>
            <p className="text-xs text-slate-600">
              Your resume is stored encrypted with AES-256-GCM and automatically anonymized (name, email, phone, years,
              and pronouns removed) before AI skill matching.
            </p>
            {actionError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{actionError}</div>}
            <textarea
              id="apply-resume-textarea"
              rows={6}
              className="input-field font-mono text-xs"
              placeholder="Paste your resume summary & technical experience..."
              value={resumeText}
              onChange={(e) => setResumeText(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setApplyJob(null)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-submit-application"
                type="button"
                disabled={resumeText.trim().length < 20 || applyMutation.isPending}
                onClick={() => applyMutation.mutate(applyJob.id)}
                className="btn-primary"
              >
                {applyMutation.isPending ? 'Submitting...' : 'Submit Application'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* New Job Posting Modal */}
      {showCreate && (
        <div className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50">
          <div className="card-surface max-w-md w-full p-6 space-y-3.5">
            <h2 className="text-lg font-semibold text-slate-900">Create Job Posting</h2>
            {actionError && <div className="p-3 rounded bg-rose-50 text-xs text-rose-800">{actionError}</div>}
            <input
              id="job-title-input"
              className="input-field"
              placeholder="Job title (e.g., Staff Backend Engineer)"
              value={jobForm.title}
              onChange={(e) => setJobForm({ ...jobForm, title: e.target.value })}
            />
            <div className="grid grid-cols-2 gap-2.5">
              <select
                id="job-dept-select"
                className="input-field"
                value={jobForm.department_id}
                onChange={(e) => setJobForm({ ...jobForm, department_id: e.target.value })}
              >
                <option value="">Department...</option>
                {(departments || []).map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
              <select
                id="job-role-select"
                className="input-field"
                value={jobForm.role_id}
                onChange={(e) => setJobForm({ ...jobForm, role_id: e.target.value })}
              >
                <option value="">Role...</option>
                {(roles || []).map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.title}
                  </option>
                ))}
              </select>
            </div>
            <textarea
              id="job-desc-input"
              rows={3}
              className="input-field"
              placeholder="Role responsibilities and expectations..."
              value={jobForm.description}
              onChange={(e) => setJobForm({ ...jobForm, description: e.target.value })}
            />
            <input
              id="job-skills-input"
              className="input-field"
              placeholder="Required skills (comma separated)"
              value={jobForm.required_skills}
              onChange={(e) => setJobForm({ ...jobForm, required_skills: e.target.value })}
            />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowCreate(false)} className="btn-secondary">
                Cancel
              </button>
              <button
                id="btn-save-job"
                type="button"
                disabled={!jobForm.title || !jobForm.role_id || !jobForm.department_id || createJobMutation.isPending}
                onClick={() => createJobMutation.mutate()}
                className="btn-primary"
              >
                Publish Job
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
