# MIRA — backend

FastAPI + WebSocket server that mediates between the React frontend and the Claude API.

## Setup

```bash
uv sync
cp .env.example .env   # then fill in ANTHROPIC_API_KEY
```

## Run

```bash
uv run uvicorn mira.server:app --host localhost --port 8765 --reload
```

## Test

```bash
uv run pytest
```
