import { describe, it, expect, vi, beforeEach } from 'vitest'
import type { AxiosResponse } from 'axios'
import { client } from '@/api/client'
import { createTask, fetchTasks, fetchTaskById, cancelTask } from '@/api/tasks'
import type { TaskCreate, TaskOut } from "@/api/schema"

const ok = <T,>(data: T) => ({ data }) as unknown as AxiosResponse<T>   // mock 的响应只有 data 有意义

// 模拟 client
vi.mock('@/api/client', () => ({
  client: { post: vi.fn(), get: vi.fn(), delete: vi.fn() },
}))

describe('API: tasks', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  })

  it('should call POST /tasks/ when createTask', async () => {
    // background
    const mockData: TaskCreate = { type: 'process', params: { file_path: '/tmp/a.txt' } }
    const mockResponse = { data: { task_id: '123' } };
    vi.mocked(client.post).mockResolvedValue(ok({ task_id: '123' }))

    // act
    const result = await createTask(mockData);

    // expect
    expect(client.post).toHaveBeenCalledWith('/tasks/', mockData);
    expect(result).toEqual(mockResponse.data);
  })

  it('should call GET /tasks/ by params when fetchTasks', async () => {
    // background
    const task: TaskOut = {
      id: '123', type: 'process', source_name: 'test.txt',
      status: 'pending', progress: 50, message: 'Processing...',
      created_at: '2026-09-04T00:00:00Z',
    }
    vi.mocked(client.get).mockResolvedValue(ok(task))

    // act
    const params: Parameters<typeof fetchTasks>[0] = { status: 'pending', page: 2 }
    const result = await fetchTasks(params)

    // expect
    expect(client.get).toHaveBeenCalledWith('/tasks/', { params: params });
    expect(result).toEqual(task)
  })

  it('should call GET /tasks/ by task_id when fetchTaskById', async () => {
    // background
    const task: TaskOut = {
      id: '123', type: 'process', source_name: 'test.txt',
      status: 'pending', progress: 50, message: 'Processing...',
      created_at: '2026-09-04T00:00:00Z',
    }
    vi.mocked(client.get).mockResolvedValue(ok(task))

    // act
    const result = await fetchTaskById('123')

    // expect
    expect(client.get).toHaveBeenCalledWith('/tasks/123');
    expect(result).toEqual(task)
  })

  it('should call DELETE /tasks/{id} when cancelTask', async () => {
    // background
    vi.mocked(client.delete).mockResolvedValue(ok(undefined));

    // act
    await cancelTask('test-1')

    // expect
    expect(client.delete).toHaveBeenCalledWith('/tasks/test-1')
  })
})