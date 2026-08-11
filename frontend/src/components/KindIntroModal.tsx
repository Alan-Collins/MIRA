import { useEffect, useRef, useState } from 'react';
import { useBackdropClose } from '../hooks/useBackdropClose';
import { useIsPhone } from '../hooks/useIsPhone';
import { navigate } from '../lib/navigate';
import { renderMarkdown } from '../lib/markdown';
import { getKindIntro, type KindIntroTabId } from '../help/kindIntros';
import type { ExerciseKind } from '../lib/exerciseCounts';

interface KindIntroModalProps {
  kind: ExerciseKind;
  onClose: () => void;
}

const tabId = (kind: string, id: KindIntroTabId) => `kind-intro-tab-${kind}-${id}`;
const panelId = (kind: string, id: KindIntroTabId) => `kind-intro-panel-${kind}-${id}`;

/**
 * The in-session orientation window for an exercise kind: a few short tabs a
 * student meets on their first session of that kind and can reopen from `?`.
 *
 * Deliberately not the help page. This is the quick reference read *beside* the
 * interface; the help page is the deliberate destination, and "Open full help"
 * is the bridge. The two share their opening text (see `help/registry.ts`).
 *
 * On a phone the tab bar has nowhere to go, so the tabs become stacked sections
 * with the whole set scrollable.
 */
export function KindIntroModal({ kind, onClose }: KindIntroModalProps) {
  const backdrop = useBackdropClose(onClose);
  const isPhone = useIsPhone();
  const intro = getKindIntro(kind);
  const [activeId, setActiveId] = useState<KindIntroTabId>('intro');
  const tabRefs = useRef<Partial<Record<KindIntroTabId, HTMLButtonElement | null>>>({});

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (!intro) return null;
  const tabs = intro.tabs;
  const active = tabs.find((t) => t.id === activeId) ?? tabs[0];

  function openFullHelp() {
    onClose();
    navigate('help', { section: intro!.helpTopicId });
  }

  /** Roving arrow-key selection, wrapping at both ends (WAI-ARIA tabs). */
  function onTabKeyDown(e: React.KeyboardEvent) {
    const index = tabs.findIndex((t) => t.id === activeId);
    let next = index;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (index + 1) % tabs.length;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (index - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = tabs.length - 1;
    else return;
    e.preventDefault();
    const id = tabs[next].id;
    setActiveId(id);
    tabRefs.current[id]?.focus();
  }

  return (
    <div className="modal-overlay" {...backdrop}>
      <div
        className="modal kind-intro-modal"
        role="dialog"
        aria-modal="true"
        aria-label={`About ${intro.title} exercises`}
      >
        <div className="modal-header">
          <h3>{intro.title}</h3>
          <button className="btn-icon" aria-label="Close intro" onClick={onClose}>×</button>
        </div>

        {isPhone ? (
          <div className="kind-intro-sections">
            {tabs.map((tab) => (
              <section key={tab.id} className="kind-intro-section">
                <h4>{tab.label}</h4>
                <article
                  className="help-content kind-intro-content"
                  dangerouslySetInnerHTML={{ __html: renderMarkdown(tab.body) }}
                />
              </section>
            ))}
          </div>
        ) : (
          <>
            <div className="kind-intro-tabs" role="tablist" aria-label={`${intro.title} topics`}>
              {tabs.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  id={tabId(kind, tab.id)}
                  aria-selected={tab.id === active.id}
                  aria-controls={panelId(kind, tab.id)}
                  tabIndex={tab.id === active.id ? 0 : -1}
                  ref={(el) => {
                    tabRefs.current[tab.id] = el;
                  }}
                  className={`kind-intro-tab${tab.id === active.id ? ' is-active' : ''}`}
                  onClick={() => setActiveId(tab.id)}
                  onKeyDown={onTabKeyDown}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <article
              role="tabpanel"
              id={panelId(kind, active.id)}
              aria-labelledby={tabId(kind, active.id)}
              tabIndex={0}
              className="help-content kind-intro-content"
              dangerouslySetInnerHTML={{ __html: renderMarkdown(active.body) }}
            />
          </>
        )}

        <div className="modal-actions">
          <button className="btn-secondary" onClick={openFullHelp}>Open full help</button>
          <button className="btn-primary" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}
