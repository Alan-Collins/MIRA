# Pair Coding Scenario — Task Tracker

## Completed ✅
(none yet)

## In Progress 🔄
- Create TASKS.md

## Pending 📋

### Backend
- [ ] Write backend tests (TDD red): test_pair_coder_persona.py + test_chat_service_pair.py
- [ ] Migrate exercises table: add mode, competence, starter_code columns (sqlite.py _apply_migrations)
- [ ] Update Exercise dataclass + _row_to_exercise + all SQL in exercise_repository.py
- [ ] Update exercise routes (ExerciseResponse, CreateExerciseRequest, UpdateExerciseRequest)
- [ ] Create docs/prompts/pair_coder_persona.md
- [ ] Create backend/src/aibil/personas/pair_coder.py
- [ ] Update backend/src/aibil/personas/registry.py (add "pair-*" prefix)
- [ ] Add RunCodeRequest to backend/src/aibil/ws/protocol.py
- [ ] Update backend/src/aibil/ws/handler.py (dispatch RunCodeRequest)
- [ ] Update chat_service.py (pair_coder on_join starter code, on_chat_message, on_run_code)
- [ ] Run backend tests — confirm green

### Frontend
- [ ] Write frontend tests (TDD red): EditableCodePanel.test.tsx + PairCodingView.test.tsx
- [ ] Update frontend/src/lib/protocol.ts (add RunCodeRequest)
- [ ] Update frontend/src/lib/convId.ts (add getPairConvId)
- [ ] Update frontend/src/lib/navigate.ts (add 'pair-coding' route)
- [ ] Update frontend/src/App.tsx (add PairCodingView case)
- [ ] Create frontend/src/components/code/EditableCodePanel.tsx
- [ ] Create frontend/src/views/PairCodingView.tsx
- [ ] Add frontend/src/styles/pair-coding.css + update index.css
- [ ] Update frontend/src/views/UserHomeView.tsx (pair_coding card)
- [ ] Extend frontend/src/views/ExerciseConfigView.tsx (Pair Coding tab)
- [ ] Run frontend tests — confirm green
- [ ] Run full test suites (backend + frontend)

## Next Step (if stopping)
Write backend tests first (TDD red phase):
- backend/tests/test_pair_coder_persona.py
- backend/tests/test_chat_service_pair.py
