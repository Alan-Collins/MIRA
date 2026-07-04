import { useEffect, useRef, useState } from 'react';
import { navigate } from '../lib/navigate';
import { renderMarkdown } from '../lib/markdown';
import { useIsPhone } from '../hooks/useIsPhone';
import { PanelToggle } from '../components/PanelToggle';
import { HELP_TOPICS, helpGroups, type HelpTopicId } from '../help/registry';

interface HelpViewProps {
  /** Optional topic id to open on mount (deep-link from a `?` button or the URL). */
  section?: string;
}

function isHelpTopicId(value: string | undefined): value is HelpTopicId {
  return !!value && HELP_TOPICS.some((t) => t.id === value);
}

type PhonePanel = 'topics' | 'content';

export function HelpView({ section }: HelpViewProps) {
  // The active topic is driven entirely by the `section` prop (a URL projection),
  // so every topic is its own shareable/back-navigable entry. Switching topics
  // goes through `navigate`, which updates the hash and re-renders us.
  const activeId: HelpTopicId = isHelpTopicId(section) ? section : HELP_TOPICS[0].id;
  const active = HELP_TOPICS.find((t) => t.id === activeId) ?? HELP_TOPICS[0];
  const groups = helpGroups();

  const isPhone = useIsPhone();
  const [phonePanel, setPhonePanel] = useState<PhonePanel>('content');
  const mainRef = useRef<HTMLElement>(null);

  function openTopic(id: HelpTopicId) {
    navigate('help', { section: id });
    if (isPhone) setPhonePanel('content');
  }

  // Note 5: reset the scroll position to the top whenever the topic changes, so a
  // new topic never opens scrolled partway down from the previous one.
  useEffect(() => {
    if (mainRef.current) mainRef.current.scrollTop = 0;
  }, [activeId]);

  // The help content uses `[…](#topic-id)` links to cross-reference other topics.
  // Intercept those clicks: a known topic id switches topics (through the router),
  // any other `#anchor` scrolls to the matching heading — either way we keep the
  // browser from writing a bare `#anchor` over the app's `#/…` route hash.
  function handleContentClick(e: React.MouseEvent<HTMLElement>) {
    const anchor = (e.target as HTMLElement).closest('a');
    const href = anchor?.getAttribute('href');
    if (!href || !href.startsWith('#')) return;
    e.preventDefault();
    const target = href.slice(1);
    if (isHelpTopicId(target)) {
      openTopic(target);
      return;
    }
    mainRef.current?.querySelector(`#${CSS.escape(target)}`)?.scrollIntoView();
  }

  const showSidebar = !isPhone || phonePanel === 'topics';
  const showContent = !isPhone || phonePanel === 'content';

  return (
    <div className="help-view">
      <header>
        <button className="btn-secondary" onClick={() => navigate('user-home')}>← Back</button>
        <h1>Help &amp; Guides</h1>
      </header>
      {isPhone && (
        <div className="help-phone-bar">
          <PanelToggle
            options={[
              { key: 'topics', label: 'Topics' },
              { key: 'content', label: active.title },
            ]}
            value={phonePanel}
            onChange={setPhonePanel}
          />
        </div>
      )}
      <div className="help-layout">
        {showSidebar && (
          <nav className="help-sidebar" aria-label="Help sections">
            {groups.map((g) => (
              <div key={g.group} className="help-sidebar-group">
                <div className="help-sidebar-group-title">{g.group}</div>
                <ul className="help-sidebar-nav">
                  {g.topics.map((topic) => (
                    <li
                      key={topic.id}
                      className={`help-sidebar-item${topic.id === activeId ? ' active' : ''}`}
                      role="button"
                      tabIndex={0}
                      aria-current={topic.id === activeId ? 'page' : undefined}
                      onClick={() => openTopic(topic.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          openTopic(topic.id);
                        }
                      }}
                    >
                      {topic.title}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        )}
        {showContent && (
          <main className="help-main" ref={mainRef}>
            <article
              className="help-content"
              onClick={handleContentClick}
              dangerouslySetInnerHTML={{ __html: renderMarkdown(active.body) }}
            />
          </main>
        )}
      </div>
    </div>
  );
}
