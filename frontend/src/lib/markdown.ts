import { marked } from 'marked';
import DOMPurify from 'dompurify';
import hljs from 'highlight.js/lib/core';
import python from 'highlight.js/lib/languages/python';
import bash from 'highlight.js/lib/languages/bash';
import { slugify } from './slugify';

hljs.registerLanguage('python', python);
hljs.registerLanguage('bash', bash);

marked.setOptions({ breaks: true, gfm: true });

// Slugified heading ids so in-page anchor links (`[…](#some-heading)`) resolve to a
// real element. `marked` stopped emitting these by default, so we add them back.
marked.use({
  renderer: {
    heading({ tokens, depth }) {
      const text = this.parser.parseInline(tokens);
      const id = slugify(this.parser.parseInline(tokens, this.parser.textRenderer));
      return `<h${depth} id="${id}">${text}</h${depth}>\n`;
    },
  },
});

const ALLOWED_URI_REGEXP =
  /^(?:(?:(?:mira|(?:f|ht)tps?|mailto|tel|callto|sms|cid|xmpp|matrix):|[^a-z]|[a-z+.\-.]+(?:[^a-z+.\-:]|$)))/i;

export function renderMarkdown(text: string): string {
  const raw = marked.parse(text, { async: false }) as string;
  return DOMPurify.sanitize(raw, {
    USE_PROFILES: { html: true },
    ALLOWED_URI_REGEXP,
  });
}

export function highlightCode(code: string, language: string): string {
  const lang = hljs.getLanguage(language) ? language : 'plaintext';
  if (lang === 'plaintext') return escapeHtml(code);
  return hljs.highlight(code, { language: lang }).value;
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}
