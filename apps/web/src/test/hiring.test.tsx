import '@testing-library/jest-dom/vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { JobBoardPage } from '../pages/hiring/JobBoardPage'

describe('Phase 5 Hiring UI', () => {
  it('renders Job Postings & Open Roles page with anonymization transparency notice', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => [],
      }),
    )

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AuthProvider>
            <JobBoardPage />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(screen.getByRole('heading', { name: /Job Postings & Open Roles/i })).toBeInTheDocument()
    expect(screen.getByText(/Resumes are automatically anonymized prior to AI skill matching/i)).toBeInTheDocument()
  })
})
