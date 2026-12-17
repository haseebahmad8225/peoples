import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, FileText, Send, Sparkles } from 'lucide-react'
import { apiFetch, type PolicyQAMessage } from '../../api/client'

const SAMPLE_QUESTIONS = [
  'How many weeks of paid parental leave are full-time employees eligible for?',
  'What is the home office equipment stipend for new hires?',
  'Can AI make hiring or termination decisions without a human?',
  'What is the company yacht reimbursement policy?',
]

export function PolicyQAPage() {
  const queryClient = useQueryClient()
  const [question, setQuestion] = useState('')

  const { data: history, isLoading } = useQuery({
    queryKey: ['policy-qa-history'],
    queryFn: () => apiFetch<PolicyQAMessage[]>('/policy-qa/history'),
  })

  const askMutation = useMutation({
    mutationFn: (q: string) =>
      apiFetch<PolicyQAMessage>('/policy-qa/ask', {
        method: 'POST',
        body: JSON.stringify({ question: q }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['policy-qa-history'] })
      setQuestion('')
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (question.trim().length >= 3) {
      askMutation.mutate(question.trim())
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">HR Policy Q&A Assistant</h1>
        <p className="text-sm text-slate-500 mt-1">
          Answers are generated via the provider-agnostic <code className="text-xs">LLMService</code> grounded strictly in
          uploaded HR policy documents — never speculating outside indexed policies.
        </p>
      </div>

      <section className="card-surface p-5 space-y-4">
        <form onSubmit={handleSubmit} className="flex gap-3">
          <input
            id="policy-qa-input"
            className="input-field flex-1"
            placeholder="Ask a question about leave, remote work stipends, privacy, or HR policies..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            required
            minLength={3}
          />
          <button
            id="btn-ask-policy"
            type="submit"
            disabled={askMutation.isPending || question.trim().length < 3}
            className="btn-primary whitespace-nowrap"
          >
            <Send className="w-4 h-4" />
            {askMutation.isPending ? 'Searching policies...' : 'Ask Assistant'}
          </button>
        </form>

        <div className="flex flex-wrap gap-2">
          {SAMPLE_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => askMutation.mutate(q)}
              disabled={askMutation.isPending}
              className="text-xs px-3 py-1.5 rounded-full bg-slate-100 hover:bg-slate-200/80 text-slate-700 transition-colors cursor-pointer"
            >
              {q}
            </button>
          ))}
        </div>
      </section>

      <div className="space-y-4">
        {isLoading && <div className="text-sm text-slate-500 py-8 text-center">Loading conversation history...</div>}

        {(history || []).map((msg) => (
          <article key={msg.id} className="card-surface p-6 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900">{msg.question}</h2>
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-[#EFF4FF] text-[#1E40AF] border border-[#BFDBFE]">
                <Sparkles className="w-3 h-3" />
                AI Grounded ({Math.round(msg.confidence * 100)}% confidence · {msg.llm_provider})
              </span>
            </div>

            <p className="text-sm text-slate-800 leading-relaxed">{msg.answer}</p>

            {msg.citations.length > 0 ? (
              <div className="space-y-2 pt-2 border-t border-slate-100">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                  <BookOpen className="w-3.5 h-3.5 text-[#1E40AF]" />
                  Grounded Source Citations ({msg.citations.length})
                </div>
                <div className="space-y-2">
                  {msg.citations.map((cit, i) => (
                    <div key={`${cit.document_id}-${cit.chunk_index}-${i}`} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                      <div className="flex items-center gap-1.5 font-medium text-slate-800">
                        <FileText className="w-3.5 h-3.5 text-slate-500" />
                        <span>{cit.title}</span>
                        <span className="font-mono text-[10px] text-slate-400">· Clause #{cit.chunk_index + 1}</span>
                      </div>
                      <p className="text-slate-600 mt-1 leading-relaxed">“{cit.excerpt}”</p>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900">
                No uploaded HR policy matched this query; the assistant refused to speculate outside documented policies.
              </div>
            )}

            <div className="text-[11px] text-slate-400 flex items-center justify-between pt-1">
              <span>{msg.disclaimer}</span>
              <span>{new Date(msg.created_at).toLocaleString()}</span>
            </div>
          </article>
        ))}

        {!isLoading && (history || []).length === 0 && (
          <div className="card-surface p-10 text-center text-sm text-slate-500">
            Ask a policy question above or click one of the starter prompts to verify grounded policy citations.
          </div>
        )}
      </div>
    </div>
  )
}
