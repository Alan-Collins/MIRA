import { useMemo } from 'react';
import { getMainConvId } from '../lib/convId';

export interface ConvIdInfo {
  convId: string;
  isPopup: boolean;
  parentConvId: string | null;
}

export function useConvId(): ConvIdInfo {
  return useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    const isPopup = params.get('popup') === '1';
    if (isPopup) {
      const convId = params.get('conv') ?? '';
      const parentConvId = params.get('parent');
      return { convId, isPopup: true, parentConvId: parentConvId ?? null };
    }
    return { convId: getMainConvId(), isPopup: false, parentConvId: null };
  }, []);
}
