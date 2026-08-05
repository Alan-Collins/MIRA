// Canned data for the guided tour. `authedFetch` short-circuits to
// `resolveTourFetch` whenever the tour is active, so the reused real views
// (dashboard, section landings, My Skills) render this data and make zero
// backend calls (design §7). Types are imported type-only from the real views
// so the shapes can never drift from production — and so importing this module
// from `auth.ts` introduces no runtime import cycle.
import type { ObjectivesResponse } from '../views/ObjectivesView';
import type { ConversationMeta } from '../components/mentor/ConversationSidebar';
import type { Banner } from '../lib/banner';

/** `GET /me/stats` — student dashboard progress meters. */
export const TOUR_STATS: { exercises: { completed: number; total: number }; objectives: { mastered: number; total: number } } = {
  exercises: { completed: 4, total: 12 },
  objectives: { mastered: 3, total: 9 },
};

/** `GET /banner` — no manager banner during the tour. */
export const TOUR_BANNER: Banner = { text: '', updated_at: '' };

/** `GET /exercises/counts` — keep every practice card active (non-zero). */
export const TOUR_EXERCISE_COUNTS: { counts: Record<string, number> } = {
  counts: {
    ta_office_hours: 3,
    pair_coding: 4,
    broken_code: 2,
    predict_run: 2,
  },
};

/**
 * `GET /me/objectives` — the assessment story the tour tells (design §4/§5):
 * a fully mastered objective, an in-progress one with mixed criteria, and the
 * DNA ambiguous-base objective the student *did* complete but only with the
 * pair partner's help — so its key criterion is `partial` + `pending_unassisted`
 * ("shown with help"), the gap the mentor chat then helps lock in with a solo
 * practice exercise. `optout_enabled` is false so the read-only tour view never
 * issues an (unmapped) optout call.
 */
export const TOUR_OBJECTIVES: ObjectivesResponse = {
  course_run: { slug: 'bio-cs1', title: 'Computing for Biology' },
  optout_enabled: false,
  sections: [
    {
      section: { id: 1, slug: 'sequences', title: 'DNA Sequences' },
      modules: [
        {
          module: { id: 1, slug: 'sequence-comparison', title: 'Sequence Comparison' },
          objectives: [
            {
              objective: {
                slug: 'dna-alphabet',
                label: 'Use the DNA alphabet to compare DNA sequences data',
                description: '',
              },
              objective_id: 101,
              student_state: 'mastered',
              can_test_out: true,
              opted_out: false,
              language: 'python',
              targeting_exercises: [
                {
                  exercise_id: 1,
                  title: 'Count mismatches',
                  kind: 'pair_coding',
                  student_completed: true,
                  state: 'finished',
                  completion: { state: 'partial', met_count: 2, total_count: 3 },
                },
              ],
              criteria: [
                { label: 'Student writes a loop to iterate over paired positions of two sequences', position: 0, student_state: 'mastered' },
                { label: 'Student implements a counter of positional mismatches', position: 1, student_state: 'mastered' },
                { label: 'Student treats A, T, C, and G as different bases', position: 2, student_state: 'mastered'}
              ],
            },
            {
              objective: {
                slug: 'loop-accumulation',
                label: 'Accumulate a running count in a loop',
                description: 'Build up a result across iterations to track loop processing.',
              },
              objective_id: 102,
              student_state: 'partial',
              can_test_out: true,
              opted_out: false,
              language: 'python',
              targeting_exercises: [
                {
                  exercise_id: 1,
                  title: 'Count mismatches',
                  kind: 'pair_coding',
                  student_completed: true,
                  state: 'finished',
                  completion: { state: 'partial', met_count: 2, total_count: 3 },
                },
              ],
              criteria: [
                { label: 'Student writes an initialisation of an accumulator', position: 0, student_state: 'mastered' },
                { label: 'Student implements an update of an accumulator when a condition is met', position: 1, student_state: 'mastered' },
                { label: 'Student interprets the total count of an accumulator after building it in a loop', position: 2, student_state: 'not_observed' },
              ],
            },
            {
              objective: {
                slug: 'ambiguous-bases',
                label: 'Understand ambiguous or unknown bases',
                description: 'Treat an N as an unknown base or missing data within sequences.',
              },
              objective_id: 103,
              student_state: 'partial',
              can_test_out: true,
              opted_out: false,
              language: 'python',
              targeting_exercises: [
                {
                  exercise_id: 1,
                  title: 'Count mismatches',
                  kind: 'pair_coding',
                  student_completed: true,
                  state: 'finished',
                  completion: { state: 'partial', met_count: 2, total_count: 3 },
                },
              ],
              criteria: [
                { label: 'Student interprets N in a sequence as indicating the base is not known',
                  position: 0,
                  student_state: 'partial',
                  pending_unassisted: true,
                },
                {
                  label: 'Student writes a comparison that excludes N positions from a mismatch count',
                  position: 1,
                  student_state: 'mastered',
                },
                {
                  label: 'Student writes a comparison that correctly handles at least one of the bases RYSWKM in a mismatch count',
                  position: 1,
                  student_state: 'not_observed',
                },
              ],
            },
          ],
        },
      ],
    },
  ],
};

/**
 * An ISO timestamp a whole number of `days` plus `minutes` before *now*. Anchoring off the current
 * instant (rather than a fixed wall-clock hour) keeps every canned timestamp strictly in the past
 * regardless of the viewer's timezone or the time of day the tour is taken — a fixed hour like 16:42
 * could otherwise land in the future for a morning viewer and render as "-1 days ago". So the active
 * "Comparing DNA sequences" chat (a few minutes ago) always reads as "today", and the others as a
 * clean "N days ago". `relativeDate` measures elapsed time, which is timezone-independent.
 */
function agoIso(days: number, minutes: number): string {
  return new Date(Date.now() - days * 86_400_000 - minutes * 60_000).toISOString();
}

/**
 * Canned mentor sidebar history (design §4). Used by the tour mentor view
 * (session 07); defined here alongside the other tour data. Dates are computed
 * relative to the day the tour runs: the active "Comparing DNA sequences" chat is
 * today and the earlier ones are spread across the preceding days, still ordered
 * oldest → newest so the sidebar's newest-first sort surfaces the current
 * conversation at the top.
 */
export const TOUR_CONVERSATIONS: ConversationMeta[] = [
  {
    conv_id: 'tour-conv-1',
    title: 'Getting started with Python loops',
    created_at: agoIso(8, 60),
    last_message_at: agoIso(8, 40),
  },
  {
    conv_id: 'tour-conv-2',
    title: 'Slicing and indexing sequences',
    created_at: agoIso(5, 60),
    last_message_at: agoIso(5, 40),
  },
  {
    conv_id: 'tour-conv-3',
    title: 'Debugging an off-by-one error',
    created_at: agoIso(2, 60),
    last_message_at: agoIso(2, 40),
    starred: true,
  },
  {
    conv_id: 'tour-conv-4',
    title: 'Comparing DNA sequences',
    created_at: agoIso(0, 30),
    last_message_at: agoIso(0, 10),
  },
];

/** Pathname → canned response body. Anything unmapped resolves to a 404. */
const TOUR_RESPONSES: Record<string, unknown> = {
  '/me/stats': TOUR_STATS,
  '/banner': TOUR_BANNER,
  '/exercises/counts': TOUR_EXERCISE_COUNTS,
  '/me/objectives': TOUR_OBJECTIVES,
};

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function pathnameOf(input: RequestInfo | URL): string {
  const raw =
    typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  try {
    return new URL(raw, window.location.origin).pathname;
  } catch {
    return raw;
  }
}

/**
 * Resolve a canned `Response` for a tour-time request, keyed on the URL
 * pathname. Mapped paths return 200 JSON; everything else returns a synthetic
 * 404 — never the network.
 */
export function resolveTourFetch(input: RequestInfo | URL): Response {
  const path = pathnameOf(input);
  const body = TOUR_RESPONSES[path];
  if (body === undefined) {
    return jsonResponse({ error: 'not_found', path }, 404);
  }
  return jsonResponse(body, 200);
}
