import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { ResizeHandle } from './ResizeHandle';
import { Tooltip } from './Tooltip';
import { buildFileTree, countFiles, type FileNode } from './fileTree';
import { formatBytes, type SandboxFile, type SandboxListing } from './exerciseDataFiles';

/** Indentation per tree level, in px. */
const INDENT = 14;

function FileRow({
  node,
  collapsed,
  onToggle,
}: {
  node: FileNode;
  collapsed: Set<string>;
  onToggle: (path: string) => void;
}) {
  const isCollapsed = collapsed.has(node.path);
  // Rows are `display: contents` so every level shares one grid (sizes and notes
  // stay in their columns), which means the indent has to live on the first cell
  // rather than on the row itself.
  const indent = { paddingLeft: `${node.depth * INDENT}px` };

  if (!node.is_dir) {
    return (
      <li className="data-file-list__row" data-depth={node.depth}>
        <span className="data-file-list__label" style={indent}>
          {/* Empty caret slot: without it a file's name would sit left of its
              sibling directories' names, breaking the tree's vertical lines. */}
          <span className="data-file-list__caret" aria-hidden="true" />
          <code className="data-file-list__name">{node.label}</code>
        </span>
        <span className="data-file-list__size">{formatBytes(node.size_bytes)}</span>
        {/* Always rendered, even when empty: rows share one grid, so a missing
            cell would pull the next row's note out of its column. */}
        <span className="data-file-list__note">{node.note}</span>
      </li>
    );
  }

  return (
    <>
      <li className="data-file-list__row" data-depth={node.depth}>
        <button
          type="button"
          className="data-file-list__label data-file-list__dir"
          aria-expanded={!isCollapsed}
          onClick={() => onToggle(node.path)}
          style={indent}
        >
          <span className="data-file-list__caret" aria-hidden="true">
            {isCollapsed ? '▸' : '▾'}
          </span>
          <code className="data-file-list__name">{node.label}/</code>
        </button>
        <span className="data-file-list__size">folder</span>
        <span className="data-file-list__note">{node.note}</span>
      </li>
      {!isCollapsed &&
        node.children.map((child) => (
          <FileRow key={child.path} node={child} collapsed={collapsed} onToggle={onToggle} />
        ))}
    </>
  );
}

/**
 * The student-facing Files panel: what is already in the working directory when
 * this exercise's code runs — the manager's uploaded data files *and* anything
 * the exercise's setup script created there.
 *
 * It sits under the terminal as a persistent panel rather than living in the
 * description modal, because students need to glance at filenames repeatedly
 * while writing code; a modal would make that a two-click round trip every time.
 * Nested directories render as a collapsible tree, since a flat list of paths
 * stops being scannable as soon as an exercise seeds more than a couple of
 * folders. Renders nothing at all when the exercise has no files, or when the
 * backend could not establish the listing — claiming "no files" would be worse
 * than saying nothing.
 */
export function ExerciseDataFileList({
  exerciseId,
  height,
  onResize,
  onResizeStart,
}: {
  exerciseId: number | null | undefined;
  /** Panel height in px. Omit to let the panel size to its content. */
  height?: number;
  /** Supplied by the view to make the panel's top edge draggable. */
  onResize?: (delta: number) => void;
  onResizeStart?: () => void;
}) {
  const [files, setFiles] = useState<SandboxFile[]>([]);
  const [open, setOpen] = useState(true);
  // Directories start expanded — the panel exists to show what is there — so
  // only the collapsed ones need tracking.
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (exerciseId == null) return;
    let cancelled = false;
    void (async () => {
      try {
        const resp = await fetch(`/exercises/${exerciseId}/sandbox-files`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (!resp.ok || cancelled) return;
        const data: SandboxListing = await resp.json();
        // "unknown" means the probe could not run (a failing setup script, no
        // runner). Better to show nothing than a list we can't stand behind.
        if (data?.status !== 'ok' || !Array.isArray(data.files)) return;
        setFiles(data.files);
      } catch {
        // Non-critical: a failed fetch just hides the panel.
      }
    })();
    return () => { cancelled = true; };
  }, [exerciseId]);

  if (exerciseId == null || files.length === 0) return null;

  const tree = buildFileTree(files);
  const fileCount = countFiles(files);

  // Prefer a top-level file for the open() example: a nested path ("archive/x.csv")
  // reads as though a path is always required, which is the opposite of the point.
  const example =
    files.find((f) => !f.is_dir && !f.name.includes('/'))?.name ??
    files.find((f) => !f.is_dir)?.name ??
    'data.txt';

  function toggleDir(path: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  return (
    <>
      {onResize && (
        <ResizeHandle direction="vertical" onResize={onResize} onDragStart={onResizeStart} />
      )}
      <div
        className="data-file-list"
        aria-label="Exercise files"
        style={height !== undefined ? { height } : undefined}
      >
        <div className="panel-header data-file-list__header">
          <Tooltip
            placement="above"
            text={`In the working directory when your code runs — open them by name, e.g. open("${example}")`}
          >
            <button
              type="button"
              className="data-file-list__toggle"
              aria-expanded={open}
              onClick={() => setOpen((v) => !v)}
            >
              <span className="data-file-list__caret" aria-hidden="true">{open ? '▾' : '▸'}</span>
              <span className="panel-title">Files ({fileCount})</span>
            </button>
          </Tooltip>
        </div>
        {open && (
          <div className="data-file-list__body">
            <ul>
              {tree.map((node) => (
                <FileRow
                  key={node.path}
                  node={node}
                  collapsed={collapsed}
                  onToggle={toggleDir}
                />
              ))}
            </ul>
          </div>
        )}
      </div>
    </>
  );
}
