import '@testing-library/jest-dom/vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { ReviewsPage } from '../pages/performance/ReviewsPage'

describe('Phase 4 Performance UI', () => {
  it('renders Review Cycles & Human-Approved AI Summaries page header', () => {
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
        <AuthProvider>
          <ReviewsPage />
        </AuthProvider>
      </QueryClientProvider>,
    )

    expect(
      screen.getByRole('heading', { name: /Review Cycles & Human-Approved AI Summaries/i }),
    ).toBeInTheDocument()
  })
})
