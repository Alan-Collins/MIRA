import { useState } from 'react';
import { navigate } from '../lib/navigate';
import { renderMarkdown } from '../lib/markdown';
import { HELP_TOPICS, helpGroups, type HelpTopicId } from '../help/registry';

interface HelpViewProps {
  /** Optional topic id to open on mount (deep-link from a `?` button). */
  section?: string;
}

function isHelpTopicId(value: string | undefined): value is HelpTopicId {
  return !!value && HELP_TOPICS.some((t) => t.id === value);
}

export function HelpView({ section }: HelpViewProps) {
  const [activeId, setActiveId] = useState<HelpTopicId>(() =>
    isHelpTopicId(section) ? section : HELP_TOPICS[0].id,
  );

  const active = HELP_TOPICS.find((t) => t.id === activeId) ?? HELP_TOPICS[0];
  const groups = helpGroups();

  return (
    <div className="help-view">
      <header>
        <button className="btn-secondary" onClick={() => navigate('user-home')}>← Back</button>
        <h1>Help &amp; Guides</h1>
      </header>
      <div className="help-layout">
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
                    onClick={() => setActiveId(topic.id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setActiveId(topic.id);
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
        <main className="help-main">
          <article
            className="help-content"
            dangerouslySetInnerHTML={{ __html: renderMarkdown(active.body) }}
          />
        </main>
      </div>
    </div>
  );
}
