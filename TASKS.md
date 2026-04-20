# Pair Coding Scenario — Task Tracker

## Completed ✅
- [x] Create TASKS.md
- [x] Write backend tests (TDD red): test_pair_coder_persona.py + test_chat_service_pair.py
- [x] Migrate exercises table: add mode, competence, starter_code columns
- [x] Update Exercise dataclass + _row_to_exercise + all SQL in exercise_repository.py
- [x] Update exercise routes (ExerciseResponse, CreateExerciseRequest, UpdateExerciseRequest)
- [x] Create docs/prompts/pair_coder_persona.md
- [x] Create backend/src/aibil/personas/pair_coder.py
- [x] Update backend/src/aibil/personas/registry.py (add "pair-*" prefix)
- [x] Add RunCodeRequest + CodePayload to backend/src/aibil/ws/protocol.py
- [x] Update backend/src/aibil/ws/handler.py (dispatch RunCodeRequest)
- [x] Update chat_service.py (pair_coder on_join, on_chat_message, _handle_pair_reply, on_run_code)
- [x] Full backend suite: 120 passed
- [x] Write frontend tests (TDD red): EditableCodePanel.test.tsx + PairCodingView.test.tsx
- [x] Update protocol.ts (RunCodeRequest, CodePayload)
- [x] Update convId.ts (getPairConvId)
- [x] Update navigate.ts ('pair-coding' route)
- [x] Update App.tsx (PairCodingView case)
- [x] Create EditableCodePanel.tsx
- [x] Create PairCodingView.tsx
- [x] Update UserHomeView.tsx (pair_coding card fetch + navigation + tests fixed)
- [x] Extend ExerciseConfigView.tsx (Pair Coding tab with mode, competence, starter_code)
- [x] Add editable-code CSS to code.css; tab-bar/run-code-btn CSS to exercise-config.css
- [x] Full frontend suite: 199 passed
- [x] Update PROGRESS.md

## All Done 🎉
Step 4 (Pair Coding scenario) is complete.
