import { useEffect, useState } from 'react';
import { getReportsAvailable } from '../services/apiClient';

/**
 * Subscribes once to /health reports_available status (coalesced across views).
 * Defaults to false until confirmed true so offline demo mode stays disabled without flash.
 */
export function useReportsAvailable(): boolean {
  const [available, setAvailable] = useState<boolean>(false);

  useEffect(() => {
    let mounted = true;
    getReportsAvailable().then((ok) => {
      if (mounted) setAvailable(ok);
    });
    return () => {
      mounted = false;
    };
  }, []);

  return available;
}
