import { type ReactElement } from 'react';
import type { TourScriptController } from './useTourScript';

/**
 * Floating transport for a scripted playback. Pinned to the top of the window (tour.css) so it
 * lines up with the TopBar and never overlaps the conversation filling the panel below. Clickable
 * by construction — the surrounding session view is otherwise inert, so this is the only
 * interactive surface during a playback step. Disappears once the script has finished.
 *
 * Controls, left → right: step back a beat · auto-play (stream on) · pause · skip to the end · step
 * forward a beat. Auto-play and Pause are each disabled when they'd be a no-op, so the pair reads
 * as a single play/pause state without hiding either affordance.
 */
export function TourPlaybackBar({ player }: { player: TourScriptController }): ReactElement | null {
  if (player.done) return null;
  return (
    <div className="tour-playback-bar" data-tour-ui="">
      <button
        type="button"
        className="btn-secondary tour-step-btn"
        onClick={player.stepBackward}
        disabled={player.atStart}
        aria-label="Step back"
        title="Step back one turn"
      >
        ◀
      </button>
      <button
        type="button"
        className="btn-secondary"
        onClick={player.play}
        disabled={player.playing}
      >
        Auto-play
      </button>
      <button
        type="button"
        className="btn-secondary"
        onClick={player.pause}
        disabled={!player.playing}
      >
        Pause
      </button>
      <button type="button" className="btn-secondary" onClick={player.skipToEnd}>
        Skip to end
      </button>
      <button
        type="button"
        className="btn-secondary tour-step-btn"
        onClick={player.stepForward}
        disabled={player.atEnd}
        aria-label="Step forward"
        title="Step forward one turn"
      >
        ▶
      </button>
    </div>
  );
}
