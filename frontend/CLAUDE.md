# Frontend — Claude Code guidance

See the root `CLAUDE.md` for the TDD workflow, commit conventions, and architecture overview.

## Structure

`frontend/src/`
- `App.tsx` — Custom event-based router (`mira:navigate`); no React Router library
- `views/` — `LoginView`, `UserHomeView`, `ManagerHomeView`, `OfficeHoursView` (TA office hours), `PairCodingView`, `MentorStandaloneView`, `MentorView` (popup), `ExerciseConfigView`, `UserManagementView`, `SystemConfigView`, `ReportingView`, `SettingsView`, `ExerciseListView` (exercise selector with custom-exercise badge), `PersonaSelectView` (per-topic TA persona chooser), `ModeSelectView` (driver/navigator chooser)
- `hooks/useWebSocket.ts` — WebSocket with 3 s auto-reconnect; token passed as URL query param
- `hooks/useChatHistory.ts` — Chat message state; `seedFromHistory`, `appendUniqueSystem`
- `lib/protocol.ts` — TypeScript discriminated unions mirroring `ws/protocol.py`
- `lib/auth.ts` — localStorage token/role/username helpers
- `lib/convId.ts` — localStorage session ID management (see convId selection rules below)
- `lib/navigate.ts` — `navigate(route, state?)` dispatches `mira:navigate` custom event; `App.tsx` reads `routeState` and passes it to views as a prop
- `components/` — `AppShell` (persistent sidebar layout wrapping non-full-screen routes; nav config in `appShellNav.ts`), `TopBar` (full-screen live-session chrome), `ManagerBanner`, `code/` (CodePanel, EditableCodePanel, DiffView, SourceView), `chat/` (ChatPanel, MessageList, MessageBubble, ChatInput), `terminal/TerminalPanel`, `mentor/` (MentorButton, ConversationSidebar)
- `styles/` — Per-view CSS files all imported in `index.css`; design tokens in `tokens.css`

## convId Selection Rules

`lib/convId.ts` provides three keying strategies. Use the right one per view:

| View | Function | Key includes |
|---|---|---|
| TA office hours | `getOrCreateConvIdForPersona` | exerciseId × topicIndex × updatedAt |
| Pair coding | `getOrCreateConvIdForPair` | exerciseId × mode × updatedAt |
| Mentor standalone / other | `getOrCreateConvId` | exerciseId |

`updatedAt` in the key means an exercise version change automatically abandons the old
conversation and starts a fresh one — no explicit reset needed.

## Navigation Pattern

Use `navigate(route, state?)` from `lib/navigate.ts` to move between views. It dispatches a
`mira:navigate` custom event. `App.tsx` listens for this event, updates its route state, and
passes `routeState` as a prop to the active view. Views should not access router state directly.

Every route except those in `App.tsx`'s `FULL_SCREEN` set (login + live WebSocket sessions:
exercises, test-out, mentor chat, code playground) renders inside `AppShell`, which supplies the
persistent sidebar. **Don't add per-page "Back"/"Home" buttons** — the sidebar is the way back.
To add or regroup a nav link, edit `STUDENT_NAV` / `MANAGER_NAV` in `components/appShellNav.ts`;
give it an `isActive` predicate if it carries route state (e.g. the `exercise-list` `kind`
links). Full-screen views keep their own `TopBar` Home/Leave-Session affordance.

## Testing Policy

- **Add a test** when you add a new hook, utility function, or component with non-trivial logic.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when the change is cosmetic, the file is a style/CSS file or type-only declaration, or the file has no testable logic (config, vite.config.ts, index.html).

Tests live alongside source files as `<module>.test.ts(x)`. Shared utilities are in
`frontend/src/test/` (setup, MockWebSocket, fixtures). Conventions:
- Vitest + `@testing-library/react` + `@testing-library/user-event`
- Descriptive test names matching the `describe/it` pattern already in use
- Avoid mocking except where necessary (WebSocket and `convId` in hook tests); integration tests preferred
- Cover error/negative cases alongside the happy path
- Run with: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Styling

All pages must follow the design system documented in `docs/style-guide.md`. Key points:

- Pure CSS with CSS custom properties only (no Tailwind)
- All color/typography tokens are in `frontend/src/styles/tokens.css`
- New page CSS files go in `frontend/src/styles/` and must be imported in `index.css`
- Use the component patterns from the style guide (cards, badges, buttons, alerts, modals, tables, sidebar) rather than inventing new ones
