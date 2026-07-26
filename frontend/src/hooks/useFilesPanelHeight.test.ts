import { describe, it, expect, beforeEach, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { useFilesPanelHeight, FILES_MIN_PX, TERM_MIN_PX } from './useFilesPanelHeight';

describe('useFilesPanelHeight', () => {
  beforeEach(() => localStorage.clear());

  function setup(termHeight = 200) {
    const setTermHeight = vi.fn();
    const { result } = renderHook(() => useFilesPanelHeight(termHeight, setTermHeight));
    return { result, setTermHeight };
  }

  it('starts at a sensible default when nothing is stored', () => {
    const { result } = setup();
    expect(result.current.filesHeight).toBeGreaterThanOrEqual(FILES_MIN_PX);
  });

  it('restores a stored height', () => {
    localStorage.setItem('mira_layout_files_px', '175');
    const { result } = setup();
    expect(result.current.filesHeight).toBe(175);
  });

  it('dragging the border up grows the files panel and shrinks the terminal', () => {
    const { result, setTermHeight } = setup(200);
    const before = result.current.filesHeight;
    act(() => {
      result.current.onDragStart();
      result.current.onResize(-40);
    });
    expect(result.current.filesHeight).toBe(before + 40);
    // The pair keeps its combined height, so the code panel above never moves.
    expect(setTermHeight).toHaveBeenCalledWith(200 - 40);
  });

  it('dragging the border down shrinks the files panel and grows the terminal', () => {
    const { result, setTermHeight } = setup(200);
    const before = result.current.filesHeight;
    act(() => {
      result.current.onDragStart();
      result.current.onResize(30);
    });
    expect(result.current.filesHeight).toBe(before - 30);
    expect(setTermHeight).toHaveBeenCalledWith(200 + 30);
  });

  it('measures each drag from where it started, not cumulatively', () => {
    const { result } = setup(200);
    const before = result.current.filesHeight;
    act(() => {
      result.current.onDragStart();
      result.current.onResize(-10);
      result.current.onResize(-25);
    });
    // The second move is an absolute offset from the drag origin.
    expect(result.current.filesHeight).toBe(before + 25);
  });

  it('will not shrink the files panel below its minimum', () => {
    localStorage.setItem('mira_layout_files_px', String(FILES_MIN_PX + 10));
    const { result } = setup(200);
    act(() => {
      result.current.onDragStart();
      result.current.onResize(500);
    });
    expect(result.current.filesHeight).toBe(FILES_MIN_PX);
  });

  it('will not squeeze the terminal below its minimum', () => {
    const { result, setTermHeight } = setup(TERM_MIN_PX + 20);
    act(() => {
      result.current.onDragStart();
      result.current.onResize(-500);
    });
    expect(setTermHeight).toHaveBeenLastCalledWith(TERM_MIN_PX);
  });

  it('persists both heights so the layout survives a reload', () => {
    const { result } = setup(200);
    act(() => {
      result.current.onDragStart();
      result.current.onResize(-20);
    });
    expect(localStorage.getItem('mira_layout_files_px')).toBe(
      String(result.current.filesHeight),
    );
    expect(localStorage.getItem('mira_layout_term_px')).toBe('180');
  });
});
