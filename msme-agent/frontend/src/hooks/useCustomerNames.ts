import { useMemo } from 'react'
import { api } from '../api/client'
import { useApi } from './useApi'

/** Customer list plus an id -> name lookup for labelling related records. */
export function useCustomers() {
  const state = useApi((signal) => api.customers(signal), [])
  const names = useMemo(
    () => new Map((state.data ?? []).map((c) => [c.id, c.name] as const)),
    [state.data],
  )
  return { ...state, names }
}
