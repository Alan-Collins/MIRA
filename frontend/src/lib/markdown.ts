import { marked } from 'marked';
import DOMPurify from 'dompurify';
import hljs from 'highlight.js/lib/core';
import python from 'highlight.js/lib/languages/python';
import bash from 'highlight.js/lib/languages/bash';
import { slugify } from './slugify';

hljs.registerLanguage('python', python);
hljs.registerLanguage('bash', bash);

// Standard-markdown line handling: a single newline is a soft wrap, not a hard break.
// `breaks: true` made wrapping depend on how the author happened to wrap the source, so
// hand-wrapped prose and model output rendered with different line breaks side by side.
// An explicit hard break (two trailing spaces, or a trailing backslash) still works.
marked.setOptions({ breaks: false, gfm: true });

// Slugified heading ids so in-page anchor links (`[…](#some-heading)`) resolve to a
// real element. `marked` stopped emitting these by default, so we add them back.
marked.use({
  renderer: {
    heading({ tokens, depth }) {
      const text = this.parser.parseInline(tokens);
      const id = slugify(this.parser.parseInline(tokens, this.parser.textRenderer));
      return `<h${depth} id="${id}">${text}</h${depth}>\n`;
    },
    // External links leave the SPA, so open them in a new tab; in-page anchors
    // and mira:// deep links keep default navigation.
    link({ href, title, tokens }) {
      const text = this.parser.parseInline(tokens);
      const titleAttr = title ? ` title="${escapeAttr(title)}"` : '';
      const external = /^https?:\/\//i.test(href);
      const targetAttr = external ? ' target="_blank" rel="noopener noreferrer"' : '';
      return `<a href="${escapeAttr(href)}"${titleAttr}${targetAttr}>${text}</a>`;
    },
  },
});

function escapeAttr(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
}

const ALLOWED_URI_REGEXP =
  /^(?:(?:(?:mira|(?:f|ht)tps?|mailto|tel|callto|sms|cid|xmpp|matrix):|[^a-z]|[a-z+.\-.]+(?:[^a-z+.\-:]|$)))/i;

export function renderMarkdown(text: string): string {
  const raw = marked.parse(text, { async: false }) as string;
  return DOMPurify.sanitize(raw, {
    USE_PROFILES: { html: true },
    ALLOWED_URI_REGEXP,
    // DOMPurify strips `target` by default; the link renderer only emits it
    // (with rel="noopener noreferrer") on external http(s) links.
    ADD_ATTR: ['target'],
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
