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
- [x] `personas/student.py` — update `format_topics(exercise)` and `build_student_persona(exercise)`
- [x] `orchestration/chat_service.py` — load active exercise in `on_join`; use dynamic topics + manager_prompt; pass `user_id` to `ensure_session`
- [x] `ws/protocol.py` — add `user_id: str | None = None` to `JoinMessage`
- [x] `ws/routes.py` — decode user from JWT, pass `user_id` to handler dispatch
- [x] `ws/handler.py` — accept `user_id` and forward to `chat_service.on_join`

## Frontend — tests first (TDD)

- [x] `views/ExerciseConfigView.test.tsx` — write tests, confirm red

## Frontend — implementation

- [x] `lib/protocol.ts` — add `user_id` to `JoinMessage`
- [x] `lib/navigate.ts` — add `'exercise-config'` to `AppRoute`
- [x] `App.tsx` — add `exercise-config` route rendering `ExerciseConfigView`
- [x] `views/UserHomeView.tsx` — fetch active exercise on mount; grey out / show title
- [x] `views/MainView.tsx` — include `user_id` (from `getUsername()`) in join message
- [x] `views/ManagerHomeView.tsx` — make "Exercise Configuration" card clickable
- [x] `views/ExerciseConfigView.tsx` — list / create / edit / activate exercises

## Final verification

- [x] Full backend suite green: 89 passed
- [x] Full frontend suite green: 173 passed

---

## Stopping point
**All tasks complete.** Step 3 is fully implemented.

## Next step if resuming
Step 4 of the roadmap: Build the Pair Coding scenario.
