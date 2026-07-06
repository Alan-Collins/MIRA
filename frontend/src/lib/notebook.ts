export class NotebookParseError extends Error {}

type IpynbCell = {
  cell_type: 'markdown' | 'code' | 'raw';
  source: string | string[];
  outputs?: IpynbOutput[];
};

type IpynbOutput =
  | { output_type: 'stream'; name?: string; text: string | string[] }
  | {
      output_type: 'execute_result' | 'display_data';
      data?: Record<string, string | string[]>;
    }
  | { output_type: 'error'; ename: string; evalue: string; traceback: string[] };

type Ipynb = {
  cells: IpynbCell[];
  metadata?: { kernelspec?: { language?: string; name?: string } };
};

// Matches ANSI escape sequences, which by definition begin with the ESC (0x1b)
// control character — flagged by no-control-regex but intentional here.
// eslint-disable-next-line no-control-regex
const ANSI_RE = /\x1b\[[0-9;?]*[ -/]*[@-~]/g;

function joinSource(src: string | string[]): string {
  return Array.isArray(src) ? src.join('') : src;
}

function fence(lang: string, body: string): string {
  const trimmed = body.endsWith('\n') ? body.slice(0, -1) : body;
  return `\`\`\`${lang}\n${trimmed}\n\`\`\``;
}

function renderOutput(out: IpynbOutput): string | null {
  if (out.output_type === 'stream') {
    return fence('text', joinSource(out.text));
  }

  if (out.output_type === 'execute_result' || out.output_type === 'display_data') {
    const plain = out.data?.['text/plain'];
    if (plain === undefined) return null;
    return fence('text', joinSource(plain));
  }

  if (out.output_type === 'error') {
    const traceback = out.traceback.map((line) => line.replace(ANSI_RE, '')).join('\n');
    return fence('text', `${out.ename}: ${out.evalue}\n${traceback}`);
  }

  return null;
}

export function ipynbToMarkdown(rawText: string): string {
  let nb: Ipynb;
  try {
    nb = JSON.parse(rawText);
  } catch (error) {
    throw new NotebookParseError(`Invalid JSON: ${(error as Error).message}`);
  }

  if (!nb || !Array.isArray(nb.cells)) {
    throw new NotebookParseError('Not a Jupyter notebook (missing cells array).');
  }

  const lang = nb.metadata?.kernelspec?.language?.toLowerCase() || 'python';
  const parts: string[] = [];
  for (const cell of nb.cells) {
    if (cell.cell_type === 'markdown') {
      parts.push(joinSource(cell.source));
    } else if (cell.cell_type === 'code') {
      parts.push(fence(lang, joinSource(cell.source)));
      for (const out of cell.outputs ?? []) {
        const rendered = renderOutput(out);
        if (rendered) parts.push(rendered);
      }
    }
  }
  return parts.join('\n\n');
}
