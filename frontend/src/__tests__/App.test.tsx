import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, act } from '@testing-library/react'
import App from '../App'
import { TOKEN_KEY } from '@/api/client'

vi.mock('@/components/LoginForm', () => ({
  default: () => <div data-testid="login-form">login</div>,
}))
vi.mock('@/components/DashboardCard', () => ({
  default: () => <div data-testid="dashboard">dashboard</div>,
}))

describe('App', () => {
  beforeEach(() => localStorage.clear())

  it('shows LoginForm when no token', () => {
    render(<App />)
    expect(screen.getByTestId('login-form')).toBeInTheDocument()
  })

  it('shows Dashboard when token exists', () => {
    localStorage.setItem(TOKEN_KEY, 'fake-token')
    render(<App />)
    expect(screen.getByTestId('dashboard')).toBeInTheDocument()
  })

  it('goes back to LoginForm on auth:expired', () => {
    localStorage.setItem(TOKEN_KEY, 'fake-token')
    render(<App />)
    act(() => { window.dispatchEvent(new Event('auth:expired')) })
    expect(screen.getByTestId('login-form')).toBeInTheDocument()
  })
})