# Pair Coding Scenario — Task Tracker

## Completed ✅
- [x] Create TASKS.md
- [x] Write backend tests (TDD red): test_pair_coder_persona.py + test_chat_service_pair.py
- [x] Migrate exercises table: add mode, competence, starter_code columns (sqlite.py _apply_migrations)
- [x] Update Exercise dataclass + _row_to_exercise + all SQL in exercise_repository.py
- [x] Update exercise routes (ExerciseResponse, CreateExerciseRequest, UpdateExerciseRequest)
- [x] Create docs/prompts/pair_coder_persona.md
- [x] Create backend/src/aibil/personas/pair_coder.py
- [x] Update backend/src/aibil/personas/registry.py (add "pair-*" prefix)
- [x] Add RunCodeRequest + CodePayload to backend/src/aibil/ws/protocol.py
- [x] Update backend/src/aibil/ws/handler.py (dispatch RunCodeRequest)
- [x] Update chat_service.py (pair_coder on_join starter code, on_chat_message, _handle_pair_reply, on_run_code)
- [x] Full backend suite: 120 passed, 0 failures
- [x] Write frontend tests (TDD red): EditableCodePanel.test.tsx + PairCodingView.test.tsx
- [x] Update frontend/src/lib/protocol.ts (add RunCodeRequest, CodePayload)
- [x] Update frontend/src/lib/convId.ts (add getPairConvId)
- [x] Update frontend/src/lib/navigate.ts (add 'pair-coding' route)
- [x] Update frontend/src/App.tsx (add PairCodingView case)
- [x] Create frontend/src/components/code/EditableCodePanel.tsx
- [x] Create frontend/src/views/PairCodingView.tsx
- [x] Update frontend/src/views/UserHomeView.tsx (pair_coding card fetch + updated test)

## In Progress 🔄
- Extend frontend/src/views/ExerciseConfigView.tsx (Pair Coding tab)

## Pending 📋
- [ ] Add frontend/src/styles/pair-coding.css (editable-code textarea) + update index.css
- [ ] Run full test suites (backend + frontend)
- [ ] Update PROGRESS.md

## Next Step (if stopping)
Add the Pair Coding tab to ExerciseConfigView.tsx, then add CSS, then run full suites.
