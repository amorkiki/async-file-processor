import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import CancelTaskButton from '../CancelTaskButton'

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}))

describe('CancelTaskButton', () => {
  const mockOnCancel = vi.fn<(_taskId: string) => Promise<void>>()
  const user = userEvent.setup();

  beforeEach(() => {
    vi.clearAllMocks();
  })

  it('should open dialog when ', async () => {
    // background
    render(<CancelTaskButton taskId="123" onCancel={mockOnCancel} />);

    // act
    await user.click(screen.getByRole('button', { name: '取消任务' }));

    // expect
    expect(screen.getByText('确认取消任务？')).toBeInTheDocument();
    expect(screen.getByText('继续执行')).toBeInTheDocument();
    expect(screen.getByText('确认取消')).toBeInTheDocument();
  })

  it('should cancel task when clicking “确认取消” button', async () => {
    // background
    mockOnCancel.mockResolvedValue(undefined)
    render(<CancelTaskButton taskId="456" onCancel={mockOnCancel} />)

    // act
    await user.click(screen.getByRole('button', { name: '取消任务' }))
    await user.click(screen.getByRole('button', { name: '确认取消' }))

    // expect
    await waitFor(() => {
      expect(mockOnCancel).toHaveBeenCalledWith('456')
    })
  })

  it('should not cancel task when clicking “继续执行” button', async () => {
    // background
    render(<CancelTaskButton taskId="456" onCancel={mockOnCancel} />);
    await user.click(screen.getByRole('button', { name: '取消任务' }));

    // act
    user.click(screen.getByRole('button', { name: '继续执行' }));

    // expect
    expect(mockOnCancel).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(screen.queryByText('确认取消任务？')).not.toBeInTheDocument();
    })
  })

  it('should disable the button when cancelling', () => {
    render(<CancelTaskButton taskId="1" onCancel={mockOnCancel} cancelling />)
    expect(screen.getByRole('button', { name: '取消任务' })).toBeDisabled()
  })
})