import { useCallback, useRef, useState } from 'react';

export const FILES_MIN_PX = 56;
export const TERM_MIN_PX = 80;
const FILES_DEFAULT_PX = 170;

const FILES_KEY = 'mira_layout_files_px';
const TERM_KEY = 'mira_layout_term_px';

/**
 * Owns the height of the Files panel and the drag on the border it shares with
 * the terminal.
 *
 * The border between two sized panels trades height between exactly those two —
 * the terminal gives up what the Files panel takes — so dragging it never moves
 * the code editor above. Both heights are persisted, since a layout the student
 * has adjusted should survive a reload.
 *
 * Pass the view's existing terminal height and its setter; the hook keeps the
 * Files height itself.
 */
export function useFilesPanelHeight(
  termHeight: number,
  setTermHeight: (height: number) => void,
) {
  const [filesHeight, setFilesHeight] = useState(
    () => Number(localStorage.getItem(FILES_KEY)) || FILES_DEFAULT_PX,
  );
  // Captured at mousedown so each mousemove is an absolute offset from the drag
  // origin rather than an increment on the previous frame.
  const startRef = useRef({ files: filesHeight, term: termHeight });

  const onDragStart = useCallback(() => {
    startRef.current = { files: filesHeight, term: termHeight };
  }, [filesHeight, termHeight]);

  const onResize = useCallback(
    (delta: number) => {
      const { files, term } = startRef.current;
      const total = files + term;
      // Dragging up (negative delta) grows the Files panel.
      const nextFiles = Math.max(
        FILES_MIN_PX,
        Math.min(total - TERM_MIN_PX, files - delta),
      );
      const nextTerm = total - nextFiles;
      setFilesHeight(nextFiles);
      setTermHeight(nextTerm);
      localStorage.setItem(FILES_KEY, String(nextFiles));
      localStorage.setItem(TERM_KEY, String(nextTerm));
    },
    [setTermHeight],
  );

  return { filesHeight, onDragStart, onResize };
}
