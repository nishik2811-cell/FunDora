import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, json } from './client'
import type { Analytics, Batch, ModelInfo, Page, Patient, Review, Screening, User } from './types'

export const useMe = () =>
  useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return (await api<{ user: User }>('/api/auth/me')).user
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: 60_000,
  })

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { username: string; password: string }) => api<{ user: User }>('/api/auth/login', { method: 'POST', ...json(body) }),
    onSuccess: (d) => qc.setQueryData(['me'], d.user),
  })
}

export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api<void>('/api/auth/logout', { method: 'POST' }),
    onSettled: () => { qc.setQueryData(['me'], null); qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }) },
  })
}

export const useModel = () => useQuery({ queryKey: ['model'], queryFn: () => api<ModelInfo>('/api/model'), staleTime: 30_000 })

const inFlight = (s?: Screening) => s && (s.status === 'queued' || s.status === 'processing')

export const useScreening = (id: string) =>
  useQuery({
    queryKey: ['screening', id],
    queryFn: () => api<Screening>(`/api/screenings/${id}`),
    // Processing is asynchronous (HTTP 202): poll until every eye has a terminal state.
    refetchInterval: (q) => (inFlight(q.state.data) ? 1500 : false),
  })

export type ScreeningFilters = { status?: string; grade?: string; referral?: string; review_status?: string; q?: string; page?: number; page_size?: number }

export const useScreenings = (f: ScreeningFilters = {}) => {
  const params = new URLSearchParams(Object.entries(f).filter(([, v]) => v !== undefined && v !== '').map(([k, v]) => [k, String(v)]))
  return useQuery({
    queryKey: ['screenings', f],
    queryFn: () => api<Page<Screening>>(`/api/screenings?${params}`),
    refetchInterval: (q) => (q.state.data?.items.some(inFlight) ? 3000 : false),
  })
}

export const usePatientHistory = (patientId: string) =>
  useQuery({ queryKey: ['history', patientId], queryFn: () => api<Page<Screening>>(`/api/patients/${patientId}/screenings?page_size=100`) })

export const usePatients = (q: string, page: number) => {
  const params = new URLSearchParams({ q, page: String(page), page_size: '25' })
  return useQuery({ queryKey: ['patients', q, page], queryFn: () => api<Page<Patient>>(`/api/patients?${params}`) })
}

export const useAnalytics = (from?: string, to?: string) => {
  const params = new URLSearchParams()
  if (from) params.set('from', from)
  if (to) params.set('to', to)
  return useQuery({ queryKey: ['analytics', from, to], queryFn: () => api<Analytics>(`/api/analytics?${params}`) })
}

export const useBatch = (id: string) =>
  useQuery({
    queryKey: ['batch', id],
    queryFn: () => api<Batch>(`/api/batches/${id}`),
    refetchInterval: (q) => (q.state.data && q.state.data.completed + q.state.data.failed < q.state.data.total ? 2000 : false),
  })

export function useSubmitReview(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: unknown) => api<Review>(`/api/screenings/${id}/reviews`, { method: 'POST', ...json(body) }),
    onSettled: () => {
      for (const key of [['screening', id], ['screenings'], ['history'], ['analytics'], ['agent-run', id]]) {
        qc.invalidateQueries({ queryKey: key })
      }
    },
  })
}

export function useResumeReview(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (review: Review) => {
      const run = await api<AgentRun>(`/api/screenings/${id}/agent-run`)
      if (run.awaiting_review == null && run.steps.length) throw new Error('Workflow status is unavailable.')
      if (run.awaiting_review) {
        await api(`/api/screenings/${id}/workflow/resume`, { method: 'POST', ...json({ expected_revision: review.revision, review_id: review.id }) })
      }
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ['agent-run', id] })
      qc.invalidateQueries({ queryKey: ['screening', id] })
    },
  })
}

export interface AgentStep {
  id: string
  node: string
  status: 'started' | 'succeeded' | 'failed' | 'retried' | 'interrupted'
  output_summary: Record<string, unknown> | string | null
  model_version?: string | null
  rule_version?: string | null
  error_code?: string | null
  started_at: string
  duration_ms?: number | null
}
export interface AgentRun { screening_id: string; phase?: string; awaiting_review?: boolean; steps: AgentStep[] }

export const useAgentRun = (id: string, live: boolean) =>
  useQuery({
    queryKey: ['agent-run', id],
    queryFn: async () => {
      try {
        return await api<AgentRun>(`/api/screenings/${id}/agent-run`)
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null // no orchestrator run recorded for this screening
        throw e
      }
    },
    refetchInterval: live ? 1500 : false,
  })
