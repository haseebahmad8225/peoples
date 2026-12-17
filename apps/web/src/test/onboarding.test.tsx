import '@testing-library/jest-dom/vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { PolicyQAPage } from '../pages/onboarding/PolicyQAPage'

describe('Phase 3 Onboarding & Admin UI', () => {
  it('renders grounded HR Policy Q&A workspace with starter prompts', async () => {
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
        <PolicyQAPage />
      </QueryClientProvider>,
    )

    expect(screen.getByRole('heading', { name: /HR Policy Q&A Assistant/i })).toBeInTheDocument()
    expect(screen.getByText(/How many weeks of paid parental leave/i)).toBeInTheDocument()
    expect(screen.getByText(/What is the home office equipment stipend/i)).toBeInTheDocument()
  })
})
