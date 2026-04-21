# Step 5 — Exercise-Session Lifecycle and Edit Warning/Reset

## Sub-tasks

### Sub-feature A: Frontend localStorage restructure
- [ ] Rewrite `frontend/src/lib/convId.ts` with new API
- [ ] Update `frontend/src/lib/convId.test.ts` for new API
- [ ] Add `ExerciseReset` to `frontend/src/lib/protocol.ts`
- [ ] Rewrite `frontend/src/views/MainView.tsx` — fetch exercise first, exercise-keyed convId, update banner, exercise_reset handler
- [ ] Rewrite `frontend/src/views/PairCodingView.tsx` — same changes as MainView
- [ ] Update `frontend/src/views/MainView.test.tsx`
- [ ] Update `frontend/src/views/PairCodingView.test.tsx`

### Sub-feature B: Active session count endpoint
- [ ] Add `GET /exercises/{id}/session-count` to `backend/src/aibil/exercise/routes.py`
- [ ] Backend tests for session-count endpoint

### Sub-feature C: Edit warning in ExerciseConfigView
- [ ] Update `frontend/src/views/ExerciseConfigView.tsx` — session-count check + warning modal
- [ ] Tests for warning modal in ExerciseConfigView

### Sub-feature D: Backend session archiving + live WS notification
- [ ] Add `ExerciseReset` to `backend/src/aibil/ws/protocol.py`
- [ ] Add `notify_exercise_reset` to `backend/src/aibil/orchestration/chat_service.py`
- [ ] Update `PUT /exercises/{id}` to archive sessions and notify
- [ ] Add `conv_repo` and `chat_service` to `app.state` in `backend/src/aibil/server.py`
- [ ] Backend tests for notify_exercise_reset + PUT archiving

## Status
In progress.
