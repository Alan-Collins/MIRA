import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { DockerfileEditor } from './DockerfileEditor';

const LONG_DOCKERFILE = `FROM python:3.12-slim\n${'RUN echo layer\n'.repeat(200)}`;

describe('DockerfileEditor', () => {
  it('bounds its own height so a long Dockerfile scrolls instead of growing', () => {
    // Pasting a real Dockerfile used to push the editor past the viewport and
    // take the page's layout with it, because the editor had no height of its
    // own to scroll within.
    const { container } = render(
      <DockerfileEditor value={LONG_DOCKERFILE} onChange={() => {}} />
    );
    const editor = container.querySelector('.cm-editor') as HTMLElement;
    expect(editor).not.toBeNull();
    const maxHeight = getComputedStyle(editor).maxHeight;
    expect(maxHeight).toBeTruthy();
    expect(maxHeight).not.toBe('none');
  });

  it('keeps a scroller so the bounded editor is still fully readable', () => {
    const { container } = render(
      <DockerfileEditor value={LONG_DOCKERFILE} onChange={() => {}} />
    );
    expect(container.querySelector('.cm-scroller')).not.toBeNull();
  });

  it('still renders the Dockerfile text it was given', () => {
    render(<DockerfileEditor value="FROM alpine\n" onChange={() => {}} />);
    expect(screen.getByLabelText('Dockerfile')).toHaveTextContent('FROM alpine');
  });
});
