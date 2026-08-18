import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import { useBackdropClose } from '../hooks/useBackdropClose';
import { renderMarkdown } from '../lib/markdown';
import { navigate, type AppRoute } from '../lib/navigate';
import { getToken } from '../lib/auth';
import { endTour, getTourStepId, setTourStepId } from './tourState';
import { TOUR_STEPS, finaleBody, type TourStep } from './steps';
import { TourSpotlight } from './TourSpotlight';

interface TourContextValue {
  /** The id of the step currently showing; lets a session view gate its playback. */
  stepId: string | null;
  /**
   * The `data-tour-id` the current step highlights, or null on modal-only /
   * playback steps. Read by chrome that must reveal the target before the user
   * can reach it — e.g. AppShell opening the phone nav drawer for a `nav-*` step.
   */
  highlight: string | null;
  /** Move to the next step (or finish the tour if this was the last). */
  advance: () => void;
  /** Abandon the tour immediately. */
  exitTour: () => void;
}

/** Exported so tests can supply a tour context without mounting the controller. */
export const TourContext = createContext<TourContextValue | null>(null);

/** Access the tour controls from within a tour session view (e.g. playback). */
export function useTour(): TourContextValue {
  const ctx = useContext(TourContext);
  if (!ctx) throw new Error('useTour must be used inside <TourController>');
  return ctx;
}

/**
 * The `data-tour-id` the active step highlights, or null when not touring or on
 * a step with no highlight. Safe to call outside a `<TourController>` (returns
 * null) so shared chrome like AppShell can consult it unconditionally.
 */
export function useTourHighlight(): string | null {
  return useContext(TourContext)?.highlight ?? null;
}

function stepById(id: string | null): TourStep | undefined {
  return TOUR_STEPS.find((s) => s.id === id);
}

interface TourControllerProps {
  /** The app's current resolved route, watched to drive route-conditioned steps. */
  route: AppRoute;
  children: ReactNode;
}

/**
 * The tour overlay. Mounted by App while the tour flag is set; it wraps the real
 * (canned-data) view and layers on the current step's modal and/or spotlight plus
 * a persistent Exit chip. Route-conditioned steps advance when the user's click
 * drives `route` to the expected value; an unexpected route (browser Back) snaps
 * back to the step's anchor route so the tour stays on rails.
 */
export function TourController({ route, children }: TourControllerProps) {
  const [stepId, setStepId] = useState<string | null>(() => getTourStepId());
  const step = stepById(stepId);

  const advance = useCallback(() => {
    const idx = TOUR_STEPS.findIndex((s) => s.id === stepId);
    const next = idx >= 0 ? TOUR_STEPS[idx + 1] : undefined;
    if (!next) {
      endTour();
      return;
    }
    setTourStepId(next.id);
    setStepId(next.id);
  }, [stepId]);

  const exitTour = useCallback(() => {
    endTour();
  }, []);

  // Drive route-conditioned steps and keep the tour on its anchor route.
  useEffect(() => {
    if (!step) return;
    if (step.floating) return; // floating steps render wherever the user is
    if (route === step.route) return; // already where this step lives
    if (step.advance.on === 'route' && route === step.advance.route) {
      advance();
      return;
    }
    // Any other route (e.g. browser Back) is off-script: snap back.
    navigate(step.route);
  }, [route, step, advance]);

  if (!step) return <>{children}</>;

  const modalBody =
    step.modal && step.id === 'finale' ? finaleBody(getToken() !== null) : step.modal?.body;

  return (
    <TourContext.Provider value={{ stepId, highlight: step.highlight ?? null, advance, exitTour }}>
      {children}
      {/* Highlight steps cut a hole; modal steps get a full blocker beneath the
          modal. Playback steps get neither — the tour session view is inert by
          construction and owns its own (clickable) Pause / Skip controls. */}
      {(step.highlight || step.modal) && (
        <TourSpotlight
          highlight={step.highlight}
          // Only prompt for a click where the click is the way on: a `route`
          // step waits on the ringed nav item/card, a `proceed` step on the
          // ringed chip. On a step that also shows a modal, the CTA advances and
          // clicking the ringed element does nothing — so it gets the ring alone.
          label={
            step.advance.on === 'route' || step.advance.on === 'proceed'
              ? 'Click here to continue'
              : undefined
          }
        />
      )}
      {step.modal && (
        <TourModal
          title={step.modal.title}
          body={modalBody ?? ''}
          cta={step.modal.cta ?? 'Next'}
          onClose={advance}
          onExit={exitTour}
          secondaryCta={step.modal.secondaryCta}
        />
      )}
      {/* On modal steps the Exit control lives inside the modal (above), so the
          floating chip row — which sits bottom-right, where a tall modal's
          primary CTA also lands — only shows on highlight/playback steps that
          have no modal to host it. A `proceed` step adds its hand-off button
          beside Exit; the step highlights it, so the spotlight rings it. */}
      {!step.modal && (
        <div className="tour-chip-row" data-tour-ui="">
          <button type="button" className="tour-exit-chip" onClick={exitTour}>
            Exit tour
          </button>
          {step.advance.on === 'proceed' && (
            <button
              type="button"
              className="tour-proceed-chip"
              data-tour-id="tour-proceed"
              onClick={advance}
            >
              Proceed
            </button>
          )}
        </div>
      )}
    </TourContext.Provider>
  );
}

interface TourModalProps {
  title: string;
  body: string;
  cta: string;
  onClose: () => void;
  onExit: () => void;
  /**
   * Optional label override for the in-modal exit button (e.g. the prologue's
   * closing modal uses "No thanks, exit"). Defaults to "Exit tour".
   */
  secondaryCta?: string;
}

function TourModal({ title, body, cta, onClose, onExit, secondaryCta }: TourModalProps) {
  const backdrop = useBackdropClose(onClose);
  // Space or Enter advances the modal, so a visitor can page through the tour from the keyboard
  // (user testing asked for this). Capture-phase + preventDefault/stopPropagation so it fires
  // exactly once — ahead of TourSpotlight's linearity guard, and pre-empting the native activation
  // of any focused modal button (which would otherwise advance a second time).
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }
    }
    document.addEventListener('keydown', onKeyDown, true);
    return () => document.removeEventListener('keydown', onKeyDown, true);
  }, [onClose]);
  return (
    <div className="modal-overlay tour-modal-overlay" data-tour-ui="" {...backdrop}>
      <div className="modal tour-modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-header">
          <h3>{title}</h3>
        </div>
        <article
          className="tour-modal-body"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(body) }}
        />
        {/* Exit sits left, the proceed CTA right (modal-actions is flex-end, so the
            Exit button's margin-right:auto pushes them apart). This keeps the
            proceed button clear of the exit affordance on tall modals. */}
        <div className="modal-actions">
          <button type="button" className="btn-secondary tour-modal-exit" onClick={onExit}>
            {secondaryCta ?? 'Exit tour'}
          </button>
          <button className="btn-primary" onClick={onClose}>
            {cta}
          </button>
        </div>
      </div>
    </div>
  );
}
