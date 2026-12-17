import '@testing-library/jest-dom/vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { AttritionDashboardPage } from '../pages/retention/AttritionDashboardPage'

describe('Phase 6 Retention Analytics UI', () => {
  it('renders Team Attrition-Risk & Retention Insights page with k>=5 privacy guarantee', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          min_group_size: 5,
          protected_attributes_used: false,
          eligible_teams_count: 2,
          suppressed_teams_count: 2,
          teams: [],
        }),
      }),
    )

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AuthProvider>
            <AttritionDashboardPage />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(screen.getByRole('heading', { name: /Team Attrition-Risk & Retention Insights/i })).toBeInTheDocument()
    expect(screen.getByText(/Privacy & Ethical AI Guarantee:/i)).toBeInTheDocument()
    expect(screen.getByText(/Protected attributes used:/i)).toBeInTheDocument()
  })
})
