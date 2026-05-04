# Frontend Style Guide

All pages in MIRA must follow this design system. The source of truth for tokens is `frontend/src/styles/tokens.css`.

---

## Technology

- Pure CSS with CSS custom properties — no Tailwind, no CSS-in-JS.
- All design tokens are defined in `frontend/src/styles/tokens.css` (`:root`).
- New page-specific CSS files go in `frontend/src/styles/` and must be imported in `frontend/src/styles/index.css`.
- Shared/reusable component styles (cards, badges, buttons, etc.) go in `frontend/src/styles/components.css` — create this file when adding the first shared pattern.

---

## Color Tokens

All tokens are CSS custom properties from `tokens.css`:

| Token | Value | Usage |
|-------|-------|-------|
| `--bg` | `#0d1117` | Body / page background |
| `--surface` | `#161b22` | Cards, panels |
| `--surface2` | `#1c2128` | Inputs, panel headers, secondary surfaces |
| `--border` | `#30363d` | All borders |
| `--border-hi` | `#388bfd44` | Highlighted / focused borders |
| `--text` | `#e6edf3` | Primary text |
| `--text-muted` | `#8b949e` | Secondary text, placeholders, labels |
| `--accent` | `#388bfd` | Primary interactive color (buttons, links, focus rings) |
| `--accent-glow` | `#388bfd33` | Focus ring box-shadow |
| `--user-bubble` | `#1c4a8a` | Chat user message background |
| `--user-border` | `#388bfd` | Chat user message border |
| `--peer-bubble` | `#1a3a2a` | Chat AI message background |
| `--peer-border` | `#3fb950` | Chat AI message border |
| `--peer-text` | `#7ee787` | Chat AI message text |
| `--add-bg` | `#1a2e1a` | Diff added line background |
| `--add-text` | `#3fb950` | Diff added line text |
| `--del-bg` | `#2e1a1a` | Diff deleted line background |
| `--del-text` | `#f85149` | Diff deleted line text |
| `--btn-bg` | `#21262d` | Secondary button background |
| `--btn-hover` | `#30363d` | Secondary button hover background |
| `--radius` | `10px` | Default border radius |

### Semantic Colors (not yet tokenized — use these literal values)

| Semantic role | Text | Background | Border |
|--------------|------|------------|--------|
| Error | `#f85149` | `#2e1a1a` | `#f8514944` |
| Success | `#3fb950` | `#1a3a2a` | `#3fb95044` |
| Warning / draft | `#d29922` | `#2d2215` | `#d2992244` |
| Info | `#58a6ff` | `#1c2e4a` | `#58a6ff44` |

---

## Typography

Two font stacks defined as tokens:

- **UI font** (`--font-ui`): `'IBM Plex Sans', 'Segoe UI', system-ui, sans-serif` — form fields, body text, buttons
- **Code font** (`--font-code`): `'JetBrains Mono', 'Fira Code', 'Cascadia Code', monospace` — labels, badges, panel titles, terminal, code

### Size and Weight Conventions

| Use case | Size | Weight | Notes |
|----------|------|--------|-------|
| Logo / brand name | 15–17px | 700 | |
| Panel / section title | 11px | 600 | uppercase, `letter-spacing: 0.08em`, code font |
| Form field label | 12px | 600 | uppercase, `letter-spacing: 0.06em`, code font |
| Body text / chat bubbles | 13–14px | 400 | |
| Timestamp / meta | 10px | 400 | uppercase |
| Badge text | 11px | 600 | uppercase, `letter-spacing: 0.05em`, code font |

---

## Spacing

Use multiples of 4px: `4 8 12 16 24 32 48`.

| Context | Value |
|---------|-------|
| Component internal padding | 12–16px |
| Between sibling form fields | 16px |
| Card internal padding | 16–24px |
| Gap between cards in a grid | 16px |
| Section margin | 24–32px |

---

## Component Patterns

Copy these patterns when adding new components. All class names below belong in `components.css` unless noted as page-specific.

### Page Layout Shell

```css
/* Full-screen page (non-overlay) */
.page-view {
  display: flex;
  flex-direction: column;
  flex: 1;
  overflow: hidden;
}

/* Centered single-panel page (e.g. login) */
.page-view--centered {
  align-items: center;
  justify-content: center;
  padding: 24px;
}
```

### Cards

```css
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 20px 24px;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.card:hover {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-glow);
}

.card--inactive {
  opacity: 0.5;
  cursor: not-allowed;
  pointer-events: none;
}
```

### Card Grid

```css
.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 16px;
}
```

### Badges

```css
.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 20px;
  font-size: 11px;
  font-weight: 600;
  font-family: var(--font-code);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.badge--active   { color: #3fb950; background: #1a3a2a; border: 1px solid #3fb95044; }
.badge--draft    { color: #d29922; background: #2d2215; border: 1px solid #d2992244; }
.badge--archived { color: var(--text-muted); background: var(--surface2); border: 1px solid var(--border); }
```

### Inputs

```css
input, textarea, select {
  background: var(--surface2);
  border: 1px solid var(--border);
  border-radius: 6px;
  color: var(--text);
  padding: 8px 12px;
  font-size: 14px;
  font-family: var(--font-ui);
  transition: border-color 0.15s, box-shadow 0.15s;
}

input:focus, textarea:focus, select:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-glow);
}

input::placeholder, textarea::placeholder { color: var(--text-muted); }
```

### Primary Button

```css
.btn-primary {
  background: var(--accent);
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 9px 16px;
  font-size: 14px;
  font-weight: 600;
  font-family: var(--font-ui);
  cursor: pointer;
  transition: opacity 0.15s;
}

.btn-primary:hover:not(:disabled) { opacity: 0.88; }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
```

### Secondary Button

```css
.btn-secondary {
  background: var(--btn-bg);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 8px 14px;
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-ui);
  cursor: pointer;
  transition: background 0.15s;
}

.btn-secondary:hover { background: var(--btn-hover); }
```

### Danger Button

```css
.btn-danger {
  background: #2e1a1a;
  color: #f85149;
  border: 1px solid #f8514944;
  border-radius: 6px;
  padding: 8px 14px;
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-ui);
  cursor: pointer;
  transition: background 0.15s;
}

.btn-danger:hover { background: #3d2020; }
```

### Small Button Modifier

Combine with `.btn-secondary` or `.btn-danger` for inline actions in tables or dense lists:

```css
.btn-sm {
  padding: 4px 10px;
  font-size: 12px;
}
```

### Button Semantics

| Class | When to use |
|-------|-------------|
| `.btn-primary` | The main call-to-action on a page or panel (e.g., Run, Start Again, Save) |
| `.btn-secondary` | Navigation, neutral, or supporting actions (e.g., About, Leave Exercise, Cancel) |
| `.btn-danger` | Destructive or session-ending actions (e.g., End Session, Delete) |
| `.btn-sm` | Modifier for inline actions inside tables or dense lists |

When multiple actions appear together in an action bar or modal footer, use `display: flex; gap: 8px;`. Right-align modal footers with `justify-content: flex-end;`. The primary or most-destructive action goes last (rightmost).

### Alert / Message Banners

Use `.alert` plus one state modifier:

```css
.alert {
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
}

.alert--error   { color: #f85149; background: #2e1a1a; border: 1px solid #f8514944; }
.alert--success { color: #3fb950; background: #1a3a2a; border: 1px solid #3fb95044; }
.alert--info    { color: #58a6ff; background: #1c2e4a; border: 1px solid #58a6ff44; }
.alert--warning { color: #d29922; background: #2d2215; border: 1px solid #d2992244; }
```

### Panel / Section Header

Matches the existing `.panel-header` / `.panel-title` pattern used in code, terminal, and chat panels:

```css
.panel-header {
  display: flex;
  align-items: center;
  padding: 8px 14px;
  background: var(--surface2);
  border-bottom: 1px solid var(--border);
}

.panel-title {
  font-family: var(--font-code);
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--text-muted);
}
```

### Data Table

```css
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.data-table th {
  font-family: var(--font-code);
  font-size: 10px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--text-muted);
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  text-align: left;
}

.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  color: var(--text);
}

.data-table tr:hover td { background: #ffffff08; }
```

### Modal / Dialog

```css
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}

.modal {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 24px;
  width: 100%;
  max-width: 480px;
  max-height: 80vh;
  overflow-y: auto;
}

.modal-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
  margin-bottom: 16px;
}

.modal-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 24px;
}
```

### Sidebar Navigation

```css
.sidebar {
  width: 220px;
  flex-shrink: 0;
  background: var(--surface);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  padding: 12px 0;
}

.sidebar-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 16px;
  font-size: 14px;
  color: var(--text-muted);
  text-decoration: none;
  transition: background 0.15s, color 0.15s;
  border-left: 2px solid transparent;
}

.sidebar-link:hover {
  background: var(--surface2);
  color: var(--text);
}

.sidebar-link.active {
  color: var(--accent);
  border-left-color: var(--accent);
  background: var(--surface2);
}
```

---

## Scrollbars

Applied globally in `global.css`:

```css
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
```

---

## Animations and Transitions

- All transitions: `0.15s` duration (`transition: <property> 0.15s`)
- New elements appearing: `animation: fadeUp 0.2s ease` — keyframe is defined in `global.css`
- Loading / connecting pulse: `animation: pulse 1s infinite` — keyframe is defined in `global.css`
