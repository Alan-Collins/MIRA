import type {
  HistoryMessage,
  HistorySnapshot,
  CodeSnapshot,
  ServerChatMessage,
  CodeUpdate,
  DiffUpdate,
  TerminalOutput,
  TerminalClear,
  CodeClear,
  SystemMessage,
  TerminalLine,
} from '../lib/protocol';

export function makeHistoryMessage(overrides: Partial<HistoryMessage> = {}): HistoryMessage {
  return { role: 'assistant', content: 'Hello', ts: '2024-01-01T12:00:00.000Z', ...overrides };
}

export function makeHistorySnapshot(convId: string, messages: HistoryMessage[] = [], code_history: CodeSnapshot[] = []): HistorySnapshot {
  return { type: 'history_snapshot', conv_id: convId, messages, code_history };
}

export function makeServerChatMessage(overrides: Partial<ServerChatMessage> = {}): ServerChatMessage {
  return {
    type: 'chat_message',
    conv_id: 'main-test',
    sender: 'Student',
    content: 'Test message',
    timestamp: '2024-01-01T12:00:00.000Z',
    ...overrides,
  };
}

export function makeCodeUpdate(overrides: Partial<CodeUpdate> = {}): CodeUpdate {
  return { type: 'code_update', filename: 'main.py', language: 'python', content: 'print("hello")', ...overrides };
}

export function makeDiffUpdate(overrides: Partial<DiffUpdate> = {}): DiffUpdate {
  return {
    type: 'diff_update',
    filename: 'main.py',
    language: 'python',
    old_content: 'print("old")',
    new_content: 'print("new")',
    ...overrides,
  };
}

export function makeTerminalOutput(lines: TerminalLine[]): TerminalOutput {
  return { type: 'terminal_output', lines };
}

export function makeTerminalClear(): TerminalClear {
  return { type: 'terminal_clear' };
}

export function makeCodeClear(): CodeClear {
  return { type: 'code_clear' };
}

export function makeSystemMessage(content: string): SystemMessage {
  return { type: 'system', content };
}
