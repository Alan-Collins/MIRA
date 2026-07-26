import type { SandboxFile } from './exerciseDataFiles';

/**
 * One node in the sandbox working directory tree.
 *
 * The backend returns a flat list of slash-separated relative paths (`data`,
 * `data/2025`, `data/2025/sales.csv`). The Files panel shows them as a
 * hierarchy, so paths are assembled into nodes here — as a pure function, kept
 * out of the component so the nesting and ordering rules are directly testable.
 */
export type FileNode = {
  /** Basename shown in the panel (the hierarchy conveys the rest of the path). */
  label: string;
  /** Full relative path — the identity used for keys, notes and the open() hint. */
  path: string;
  size_bytes: number;
  is_dir: boolean;
  uploaded: boolean;
  note: string;
  /** 0 for a top-level entry; drives indentation. */
  depth: number;
  children: FileNode[];
};

function emptyDir(label: string, path: string, depth: number): FileNode {
  return {
    label,
    path,
    size_bytes: 0,
    is_dir: true,
    uploaded: false,
    note: '',
    depth,
    children: [],
  };
}

/** Directories first, then files, each alphabetically — familiar `ls` ordering. */
function sortLevel(nodes: FileNode[]): FileNode[] {
  const sorted = [...nodes].sort((a, b) => {
    if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
    return a.label.localeCompare(b.label);
  });
  for (const node of sorted) node.children = sortLevel(node.children);
  return sorted;
}

export function buildFileTree(files: SandboxFile[]): FileNode[] {
  const roots: FileNode[] = [];
  const byPath = new Map<string, FileNode>();

  for (const file of files) {
    const segments = (file.name ?? '').split('/').filter(Boolean);
    if (segments.length === 0) continue;

    // Walk (creating where needed) the directories on the way to this entry. A
    // parent is normally present in the listing, but synthesising it keeps a file
    // visible even if the listing arrives without one.
    let parentChildren = roots;
    let prefix = '';
    for (let i = 0; i < segments.length - 1; i++) {
      prefix = prefix ? `${prefix}/${segments[i]}` : segments[i];
      let node = byPath.get(prefix);
      if (node === undefined) {
        node = emptyDir(segments[i], prefix, i);
        byPath.set(prefix, node);
        parentChildren.push(node);
      }
      parentChildren = node.children;
    }

    const path = segments.join('/');
    const existing = byPath.get(path);
    if (existing !== undefined) {
      // A synthesised placeholder now has its real entry: fill in the details.
      existing.size_bytes = file.size_bytes;
      existing.is_dir = file.is_dir;
      existing.uploaded = file.uploaded;
      existing.note = file.note ?? '';
      continue;
    }
    const node: FileNode = {
      label: segments[segments.length - 1],
      path,
      size_bytes: file.size_bytes,
      is_dir: file.is_dir,
      uploaded: file.uploaded,
      note: file.note ?? '',
      depth: segments.length - 1,
      children: [],
    };
    byPath.set(path, node);
    parentChildren.push(node);
  }

  return sortLevel(roots);
}

/** How many actual files (not directories) the listing holds, at any depth. */
export function countFiles(files: SandboxFile[]): number {
  return files.filter((f) => !f.is_dir && (f.name ?? '').trim() !== '').length;
}
