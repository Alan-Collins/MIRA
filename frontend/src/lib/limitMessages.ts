/**
 * The notice a student sees when a turn is refused for spending.
 *
 * Kept in one place because six live-session views raise it and they must not
 * drift apart. Deliberately period-agnostic: the limit is per day *or* per week
 * (a manager setting), and a session view has no reason to fetch that just to
 * word a sentence — so it points at Home, where the usage widget shows the
 * period, the percentage used, and when it resets.
 */
export const SPEND_LIMIT_MESSAGE =
  "You've reached your usage limit. Your Home page shows how much you've used " +
  'and when it resets.';

export const TOO_FAST_MESSAGE =
  'Please wait a moment before sending another message.';
