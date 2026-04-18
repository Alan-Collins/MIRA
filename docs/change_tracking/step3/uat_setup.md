# UAT Pre-flight Setup — Step 3

Run these steps in order before executing `uat_step3.md`. Each step includes a verification command so the setup can be confirmed programmatically.

---

## 1. Start the backend server

```bash
cd /home/alan/AIBiL_learn/backend
uv run uvicorn aibil.server:app --host localhost --port 8765 --reload
```

Run in the background. Verify it is up:

```bash
curl -s -o /dev/null -w "%{http_code}" \
  -X POST http://localhost:8765/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"changeme"}'
# Expected: 200
```

---

## 2. Start the frontend dev server

```bash
cd /home/alan/AIBiL_learn/frontend
PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm run dev
```

Run in the background. Verify it is up:

```bash
curl -s -o /dev/null -w "%{http_code}" http://localhost:5173
# Expected: 200
```

---

## 3. Verify the Anthropic API key is set

```bash
grep -q "ANTHROPIC_API_KEY=sk-" /home/alan/AIBiL_learn/backend/.env \
  && echo "API key present" || echo "MISSING — Sections 4.1 and 4.2 will fail"
```

If missing, copy `.env.example` and add the key before running Section 4.

---

## 4. Obtain a manager token for curl checks

```bash
MANAGER_TOKEN=$(curl -s -X POST http://localhost:8765/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"changeme"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
echo "Manager token: ${MANAGER_TOKEN:0:20}..."
```

Export `MANAGER_TOKEN` — it is used in Section 5 curl checks.

---

## 5. Note the SQLite DB path

```bash
grep "AIBIL_DB_PATH" /home/alan/AIBiL_learn/backend/.env 2>/dev/null \
  || echo "DB path: backend/aibil.sqlite (default)"
```

For checks that require a clean DB (3.1, 4.3), restart the backend with:

```bash
AIBIL_DB_PATH=/tmp/uat_fresh.sqlite uv run uvicorn aibil.server:app --host localhost --port 8765
```

---

## 6. sqlite3 substitution

The `sqlite3` CLI may not be installed. Use this Python equivalent for Section 5.3:

```bash
python3 -c "
import sqlite3
db = 'backend/aibil.sqlite'  # adjust if AIBIL_DB_PATH is set
conn = sqlite3.connect(db)
rows = conn.execute('SELECT conv_id, kind, user_id FROM sessions ORDER BY rowid DESC LIMIT 5').fetchall()
for r in rows: print(r)
"
```

---

## Setup Complete

Proceed to `uat_step3.md` once all checks above return the expected values.
