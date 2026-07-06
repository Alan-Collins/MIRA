import { useState } from 'react';

export interface ConvIdInfo {
  convId: string;
  isPopup: boolean;
  parentConvId: string | null;
}

// The conv info is derived from the URL, which is fixed for a mounted popup, so
// a lazy useState initializer computes it once and keeps a stable reference.
export function useConvId(): ConvIdInfo {
  const [info] = useState<ConvIdInfo>(() => {
    const params = new URLSearchParams(window.location.search);
    const isPopup = params.get('popup') === '1';
    if (isPopup) {
      const convId = params.get('conv') ?? '';
      const parentConvId = params.get('parent');
      return { convId, isPopup: true, parentConvId: parentConvId ?? null };
    }
    return { convId: '', isPopup: false, parentConvId: null };
  });
  return info;
}
