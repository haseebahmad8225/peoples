import '@testing-library/jest-dom/vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { LoginPage } from '../pages/auth/LoginPage'
import { ActionBadge, RoleBadge, StageBadge } from '../components/Badges'

describe('PeopleOS Core UI Components', () => {
  it('renders lifecycle, role, and audit action badges accurately', () => {
    render(
      <div>
        <StageBadge stage="candidate" />
        <StageBadge stage="employee" />
        <StageBadge stage="alumni" />
        <RoleBadge role="manager" />
        <ActionBadge action="DECISION" />
      </div>,
    )
    expect(screen.getByText('candidate')).toBeInTheDocument()
    expect(screen.getByText('employee')).toBeInTheDocument()
    expect(screen.getByText('alumni')).toBeInTheDocument()
    expect(screen.getByText('manager')).toBeInTheDocument()
    expect(screen.getByText('DECISION')).toBeInTheDocument()
  })

  it('switches demo role credentials and toggles candidate registration on LoginPage', () => {
    vi.stubGlobal('fetch', vi.fn())
    const queryClient = new QueryClient()
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AuthProvider>
            <LoginPage />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    const emailInput = screen.getByLabelText(/email address/i) as HTMLInputElement
    expect(emailInput.value).toBe('admin@peopleos.io')

    fireEvent.click(screen.getByRole('button', { name: /manager/i }))
    expect(emailInput.value).toBe('manager@peopleos.io')

    fireEvent.click(screen.getByRole('button', { name: /candidate registration/i }))
    expect(screen.getByLabelText(/first name/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /create candidate account/i })).toBeInTheDocument()
  })
})
