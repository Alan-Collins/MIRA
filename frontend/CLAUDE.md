# Frontend — Claude Code guidance

See the root `CLAUDE.md` for the TDD workflow, commit conventions, and architecture overview.

## Structure

`frontend/src/`
- `App.tsx` — Custom event-based router (`mira:navigate`); no React Router library
- `views/` — `LoginView`, `UserHomeView`, `ManagerHomeView`, `OfficeHoursView` (TA office hours), `PairCodingView`, `MentorStandaloneView`, `MentorView` (popup), `ExerciseConfigView`, `UserManagementView`, `SystemConfigView`, `RunnerImagesView` (build and manage sandbox images; upload seeds the editor, the stored text is the source of truth, and the build log polls `/build-log?since=` at 1 s, with a **Cancel build** button (`POST /cancel`) whenever the image reads `building` — including a row orphaned by a restart, which the manager meets on a plain page load. Polls carry a generation counter bumped by `stopPolling`, so a request in flight when the manager cancels or opens another image is dropped on arrival instead of appending stale output and re-arming the loop. The page owns its own scrolling — the shell's content pane is `overflow: hidden` — and the Dockerfile/build-log panels take a fixed, `ResizeHandle`-driven height remembered in `localStorage`, so the actions stay reachable under a long Dockerfile. The **Architecture** select (blank = infer) and the **Tool checks** textarea (one command per line) are build/verify inputs sent as `platform` and `tool_checks`. Build-context files attach to a *saved* image, so that section is inert while creating; both file endpoints answer with the whole refreshed image because either can flip a built one back to `draft`), `ReportingView`, `SettingsView`, `ExerciseListView` (exercise selector with custom-exercise badge), `PersonaSelectView` (per-topic TA persona chooser)

Pair coding is **driver-only** in practice. Navigator mode (the AI writes, the student
directs) proved too passive — the student types very little — so the Mode picker is withdrawn
from `ExerciseConfigView` and every new pair exercise saves as `driver`. Nothing was deleted:
`pair_coder_nav_persona.md`, `NavigatorCodePanel`, `verbFit`'s navigator rules and the `mode`
column all stand, an exercise already saved as navigator still runs, and `launchExercise`
still reads the mode off the exercise row. Don't write student-facing copy that covers
navigator, and don't report driver-only help text as a bug.
- `hooks/useWebSocket.ts` — WebSocket with 3 s auto-reconnect; token passed as URL query param
- `hooks/useChatHistory.ts` — Chat message state; `seedFromHistory`, `appendUniqueSystem`
- `lib/protocol.ts` — TypeScript discriminated unions mirroring `ws/protocol.py`
- `lib/auth.ts` — localStorage token/role/username helpers
- `lib/convId.ts` — localStorage session ID management (see convId selection rules below)
- `lib/navigate.ts` — `navigate(route, state?)` dispatches `mira:navigate` custom event; `App.tsx` reads `routeState` and passes it to views as a prop
- `components/` — `AppShell` (persistent sidebar layout wrapping non-full-screen routes; nav config in `appShellNav.ts`), `TopBar` (full-screen live-session chrome), `ManagerBanner`, `code/` (CodePanel, EditableCodePanel, DiffView, SourceView), `chat/` (ChatPanel, MessageList, MessageBubble, ChatInput), `terminal/TerminalPanel`, `ExerciseDataFileList` (student Files panel — the exercise's sandbox working directory, shown beneath the terminal in the office-hours, pair and broken-code views. **Not** in `PredictRunView`: predict-run's setup is per snippet and privileged, so neither the panel nor the coach's `{sandbox_files}` prompt block exists there), `SandboxFilesSection` (the manager-side view of that same listing, with per-file notes), `RunnerImagePicker` (sandbox-image selector; only *ready* images are ever offered, since a draft would silently fall back to the default at run time), `PlaygroundSandboxPanel` (the code playground's right-hand pane: the sandbox setup script and the files mounted into the working directory — the two things an exercise supplies that the playground has nowhere to inherit. The script uses the exercise form's own `CodeField`, so what works here pastes straight into an exercise; it is client-owned, kept in `localStorage` and sent with each run rather than saved first, since `user_ui_state` caps values at 200 characters by design. Files are server-side — they are bytes to mount — and can be uploaded, pasted as text, or copied from an existing exercise, which fills the script field too. A third section sets the run's memory cap and timeout, blank meaning the deployment default; every playground run then prints what it actually used against them, which is how an author arrives at the numbers to put on the exercise), `mentor/` (MentorButton, ConversationSidebar)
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

The nav is **section-first**: the sidebar lists *sections*, not individual tools. A section
with 2+ items links to a **landing page** (`SectionLandingView`) — a card grid, with
descriptions and (for Practice) exercise-availability greying. A single-item section links
straight to its one tool. `STUDENT_SECTIONS` / `MANAGER_SECTIONS` in `components/appShellNav.ts`
are the **single source of truth** for both the sidebar and the landing pages, so the two can't
drift. To add/move a tool, edit the relevant `NavSection.items` (label, `route`, `description`,
optional `availabilityKind`); a section lights up in the sidebar when the current route is in
its `memberRoutes`. Each multi-item section needs a unique `landingRoute` registered in the
`AppRoute` union, `routeUrl.ts` `SEGMENT_BY_ROUTE`, and `App.tsx` `renderRoute()`
(via `findSectionByLandingRoute`). Home views are dashboards, not nav mirrors. Availability
counts come from the shared `lib/exerciseCounts.ts` (`useExerciseCounts` + `cardClass`).
Full-screen views keep their own `TopBar` Home/Leave-Session affordance.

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

## `dangerouslySetInnerHTML` must carry a memoized object

React 19 decides whether a DOM prop changed by comparing the prop *value* with `===`, and for
`dangerouslySetInnerHTML` that value is the `{ __html }` object — it never compares the HTML
string. A fresh object literal is therefore always "changed", and React assigns
`element.innerHTML` again, tearing down and rebuilding the subtree even when the markup is
byte-identical. That collapses any text selection inside it and drops clicks that land mid-render.

So anything rendered into a view that re-renders (chat, code panels) must memoize the object:

```tsx
const body = useMemo(() => ({ __html: renderMarkdown(text) }), [text]);
<div dangerouslySetInnerHTML={body} />
```

`MessageBubble`, `SourceView` and `DiffView` are also wrapped in `memo` so an unrelated render of
the parent does no work at all — which is why their callback props must keep a stable identity
(`useCallback` in the view, and the list passes `onMessageClick` straight down rather than an
inline `() => onMessageClick(e.ts)`). Cold surfaces — modals, tooltips, review panels — render
once and don't need either.

## Type checking

**Every frontend change must end with a clean `npx tsc -b`.** Vitest strips types rather than
checking them, so a green test run says nothing about whether the build compiles — a type error
can pass all 1800 tests and still break `npm run build` (`tsc -b && vite build`).

```bash
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npx tsc -b
```

**`tsc --noEmit -p tsconfig.json` is not a substitute — it checks nothing.** The root
`tsconfig.json` is a solution file: `"files": []` plus references to `tsconfig.app.json` and
`tsconfig.node.json`. Pointing `-p` at it type-checks an empty file list and exits 0 no matter
what is broken. Only `-b` (build mode) walks the references.

## Styling

All pages must follow the design system documented in `docs/style-guide.md`. Key points:

- Pure CSS with CSS custom properties only (no Tailwind)
- All color/typography tokens are in `frontend/src/styles/tokens.css`
- New page CSS files go in `frontend/src/styles/` and must be imported in `index.css`
- Use the component patterns from the style guide (cards, badges, buttons, alerts, modals, tables, sidebar) rather than inventing new ones
