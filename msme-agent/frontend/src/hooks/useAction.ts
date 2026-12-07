import { useCallback, useState } from 'react'

/** Tracks a user-triggered async action (mutation): pending flag + error. */
export function useAction<A extends unknown[], R>(action: (...args: A) => Promise<R>) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<Error>()

  const run = useCallback(
    async (...args: A): Promise<R | undefined> => {
      setPending(true)
      setError(undefined)
      try {
        return await action(...args)
      } catch (err) {
        setError(err as Error)
        return undefined
      } finally {
        setPending(false)
      }
    },
    [action],
  )

  return { run, pending, error, clearError: () => setError(undefined) }
}
