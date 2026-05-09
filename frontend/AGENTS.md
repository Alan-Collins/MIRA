# Frontend AGENTS

Read the root `AGENTS.md` for the overall project model, startup commands, and repo-wide testing
workflow. This file covers frontend-specific orientation and change patterns.

## Key Locations

- `frontend/src/App.tsx` is the top-level router and route-state coordinator.
- `frontend/src/lib/navigate.ts` is the navigation entrypoint and dispatches the custom
  `mira:navigate` event.
- `frontend/src/lib/convId.ts` owns conversation ID selection and persistence rules.
- `frontend/src/lib/protocol.ts` mirrors `backend/src/mira/ws/protocol.py` and should stay in
  sync with backend payload shapes.
- `frontend/src/hooks/useWebSocket.ts` manages WebSocket connection behavior and reconnect logic.
- `frontend/src/styles/tokens.css` is the source of truth for design tokens.

## Key Conventions

- Use `navigate(route, state?)` from `frontend/src/lib/navigate.ts` for view changes; views
  should not invent their own routing mechanism.
- Treat `frontend/src/lib/protocol.ts` and `backend/src/mira/ws/protocol.py` as a coupled pair.
- Keep new page styles in `frontend/src/styles/` and import them through `index.css`.
- Follow the design system documented in `docs/style-guide.md`; prefer existing component and
  token patterns over inventing new visual primitives.

## convId Rules

Use the correct `convId` helper for each workflow:

- TA office hours: `getOrCreateConvIdForPersona`
- Pair coding: `getOrCreateConvIdForPair`
- Mentor standalone and other simple exercise flows: `getOrCreateConvId`

The keyed `updatedAt` behavior is significant: when an exercise version changes, the app should
start a fresh conversation automatically rather than reusing the prior one.

## Testing Policy

- Add a test when introducing or changing non-trivial logic in a hook, utility, or component.
- Update tests when intentionally changing existing behavior.
- Skip new tests for pure CSS changes, type-only changes, or files with no testable logic.
- Always run the full test suite after changes to check for regressions.

Frontend tests live alongside source files as `*.test.ts` or `*.test.tsx`. Shared test helpers
live in `frontend/src/test/`.

Run frontend tests with:

`cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`
