import { useEffect, useRef } from 'react'

/** While `failed` is true, calls `retry` as soon as the server can be reached again (see reportConnection in apiClient.js). */
export default function useRetryWhenBack(failed, retry) {
  const latest = useRef(retry)
  latest.current = retry
  useEffect(() => {
    if (!failed) return undefined
    const onConnection = event => { if (event.detail?.reachable) latest.current() }
    window.addEventListener('hirex:connection', onConnection)
    return () => window.removeEventListener('hirex:connection', onConnection)
  }, [failed])
}
