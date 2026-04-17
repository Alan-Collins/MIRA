# Step 3 Task Tracker

## Status
Last updated: starting backend persona/chat_service changes.

## Backend — persona & session

- [x] `storage/schema.sql` — add exercises table + `user_id` column on sessions
- [x] `storage/base.py` — add `user_id` field to `Session` dataclass
- [x] `storage/sqlite.py` — update `ensure_session` / `get_session` for `user_id`
- [x] `storage/exercise_repository.py` — `ExerciseRepository` CRUD
- [x] `exercise/__init__.py` + `exercise/routes.py` — 5 HTTP endpoints
- [x] `server.py` — wire up `ExerciseRepository` and exercise router
- [x] `tests/test_exercise_repository.py` — 32 tests, all green
- [x] `tests/test_exercise_routes.py` — all green
- [ ] `personas/student.py` — update `format_topics(exercise)` and `build_student_persona(exercise)`
- [ ] `orchestration/chat_service.py` — load active exercise in `on_join`; use dynamic topics + manager_prompt; pass `user_id` to `ensure_session`
- [ ] `ws/protocol.py` — add `user_id: str | None = None` to `JoinMessage`
- [ ] `ws/routes.py` — decode user from JWT, pass `user_id` to handler dispatch
- [ ] `ws/handler.py` — accept `user_id` and forward to `chat_service.on_join`

## Frontend — tests first (TDD)

- [ ] `views/ExerciseConfigView.test.tsx` — write tests, confirm red

## Frontend — implementation

- [ ] `lib/protocol.ts` — add `user_id` to `JoinMessage`
- [ ] `lib/navigate.ts` — add `'exercise-config'` to `AppRoute`
- [ ] `App.tsx` — add `exercise-config` route rendering `ExerciseConfigView`
- [ ] `views/UserHomeView.tsx` — fetch active exercise on mount; grey out / show title
- [ ] `views/MainView.tsx` — include `user_id` (from `getUsername()`) in join message
- [ ] `views/ManagerHomeView.tsx` — make "Exercise Configuration" card clickable
- [ ] `views/ExerciseConfigView.tsx` — list / create / edit / activate exercises

## Final verification

- [ ] Full backend suite green: `cd backend && uv run pytest`
- [ ] Full frontend suite green: `cd frontend && npm test`

---

## Stopping point
_Not yet stopped — work in progress._

## Next step if resuming
Start with `personas/student.py`: update `format_topics` to accept `Exercise | None`, update `build_student_persona` to accept and use it.
