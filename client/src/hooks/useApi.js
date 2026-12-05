import { useEffect, useState } from 'react';

/** Runs `load` when `key` changes (and `enabled` is true); ignores stale responses. */
export default function useApi(load, key, enabled = true) {
  const [state, setState] = useState({ loading: enabled, data: null, error: null });
  useEffect(() => {
    if (!enabled) return undefined;
    let canceled = false;
    setState((current) => ({ ...current, loading: true, error: null }));
    load()
      .then((data) => { if (!canceled) setState({ loading: false, data, error: null }); })
      .catch((error) => { if (!canceled) setState({ loading: false, data: null, error }); });
    return () => { canceled = true; };
    // `key` captures every input of `load`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);
  return state;
}
