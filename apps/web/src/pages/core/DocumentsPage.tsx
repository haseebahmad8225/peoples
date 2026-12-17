import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, Lock, Upload } from 'lucide-react'
import { apiDownload, apiFetch, type DocumentItem } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

export function DocumentsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [title, setTitle] = useState('')
  const [category, setCategory] = useState('other')
  const [file, setFile] = useState<File | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)

  const isHrAdmin = user?.system_role === 'admin' || user?.system_role === 'hr'

  const { data: docs, isLoading } = useQuery({
    queryKey: ['documents'],
    queryFn: () => apiFetch<DocumentItem[]>('/documents'),
  })

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('Please choose a file')
      const form = new FormData()
      form.append('file', file)
      form.append('title', title || file.name)
      form.append('category', category)
      return apiFetch<DocumentItem>('/documents', { method: 'POST', body: form })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['documents'] })
      setTitle('')
      setFile(null)
      setUploadError(null)
    },
    onError: (err: Error) => setUploadError(err.message),
  })

  const handleUpload = (e: React.FormEvent) => {
    e.preventDefault()
    uploadMutation.mutate()
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Document Vault</h1>
        <p className="text-sm text-slate-500 mt-1">
          Personal documents are AES-256-GCM encrypted at rest; every download is recorded in the audit log.
        </p>
      </div>

      <form onSubmit={handleUpload} className="card-surface p-5 grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
        <div className="md:col-span-4">
          <label className="block text-xs font-medium text-slate-700 mb-1">Document Title</label>
          <input
            id="doc-title-input"
            className="input-field"
            placeholder="e.g., Remote Work Policy 2026"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
          />
        </div>
        <div className="md:col-span-3">
          <label className="block text-xs font-medium text-slate-700 mb-1">Category</label>
          <select
            id="doc-category-select"
            className="input-field"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="resume">Resume</option>
            <option value="certification">Certification</option>
            <option value="id_document">ID Document</option>
            {isHrAdmin && <option value="hr_policy">HR Policy (Company-wide)</option>}
            <option value="other">Other</option>
          </select>
        </div>
        <div className="md:col-span-3">
          <label className="block text-xs font-medium text-slate-700 mb-1">File</label>
          <input
            id="doc-file-input"
            type="file"
            className="input-field text-xs py-1.5"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            required
          />
        </div>
        <div className="md:col-span-2">
          <button id="btn-upload-doc" type="submit" disabled={uploadMutation.isPending || !file} className="btn-primary w-full">
            <Upload className="w-4 h-4" />
            Upload
          </button>
        </div>
        {uploadError && <div className="md:col-span-12 text-xs text-rose-700">{uploadError}</div>}
      </form>

      <div className="card-surface overflow-hidden">
        {isLoading ? (
          <div className="py-10 text-center text-sm text-slate-500">Loading documents...</div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E4E7EC] bg-slate-50/70 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                <th className="py-3 px-4">Document</th>
                <th className="py-3 px-4">Category</th>
                <th className="py-3 px-4">Storage Security</th>
                <th className="py-3 px-4">SHA-256</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E7EC] text-sm">
              {(docs || []).map((doc) => (
                <tr key={doc.id} className="hover:bg-slate-50/70">
                  <td className="py-3.5 px-4">
                    <div className="flex items-center gap-2.5">
                      <FileText className="w-4 h-4 text-slate-400 shrink-0" />
                      <div>
                        <div className="font-medium text-slate-900">{doc.title}</div>
                        <div className="text-xs text-slate-500">
                          {doc.mime_type} · {(doc.size_bytes / 1024).toFixed(1)} KB
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="py-3.5 px-4 text-slate-700">
                    {({
                      hr_policy: 'HR Policy',
                      id_document: 'ID Document',
                      gdpr_export: 'GDPR Export',
                      resume: 'Resume',
                      certification: 'Certification',
                      offer_letter: 'Offer Letter',
                      signed_contract: 'Signed Contract',
                      other: 'Other',
                    } as Record<string, string>)[doc.category] || doc.category.replace(/_/g, ' ')}
                  </td>
                  <td className="py-3.5 px-4">
                    {doc.is_encrypted ? (
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
                        <Lock className="w-3 h-3" />
                        AES-256-GCM
                      </span>
                    ) : (
                      <span className="text-xs text-slate-500">Internal Policy</span>
                    )}
                  </td>
                  <td className="py-3.5 px-4 font-mono text-xs text-slate-500">{doc.sha256_checksum.slice(0, 14)}…</td>
                  <td className="py-3.5 px-4 text-right">
                    <button
                      type="button"
                      onClick={() => apiDownload(`/documents/${doc.id}/download`, doc.title)}
                      className="btn-secondary text-xs py-1 px-2.5"
                    >
                      <Download className="w-3.5 h-3.5" />
                      Download
                    </button>
                  </td>
                </tr>
              ))}
              {(docs || []).length === 0 && (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-sm text-slate-500">
                    No accessible documents found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
