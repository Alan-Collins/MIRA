/**
 * Per-turn character budgets, mirroring `backend/src/mira/code_change.py`.
 *
 * A chat turn is three separately-budgeted parts, because three different
 * parties spend them: the student types the chat body, the exercise decides how
 * big the code is, and the program decides how much it printed. One shared
 * budget meant a typed message was refused for the size of the code it asked
 * about, quoting a chat limit the student had not come close to.
 */

export const MAX_CHAT_CONTENT_CHARS = 2000;
export const MAX_CHAT_CODE_CHARS = 3000;
export const MAX_TERMINAL_ATTACHMENT_CHARS = 2000;

// Fraction of a clipped run's output kept from the front. The tail carries the
// traceback and the final result — the usual reason for sharing output at all —
// so it gets the larger share; the head carries what a long dump was doing
// before it got there.
const HEAD_SHARE = 0.4;

/**
 * Bound run output to `limit` characters, keeping both ends and stating what
 * went missing. The marker matters as much as the clipping: without it the
 * persona reasons about a clipped dump as though it were the whole run.
 *
 * Returns the omitted count alongside the text so the student can be told the
 * same thing the persona is — otherwise only the persona knows the run was cut.
 */
export function clipTerminalOutputDetailed(
  text: string,
  limit: number = MAX_TERMINAL_ATTACHMENT_CHARS,
): { text: string; omitted: number } {
  if (text.length <= limit) return { text, omitted: 0 };
  let omitted = text.length - limit;
  let headLen = 0;
  let tailLen = 0;
  let marker = '';
  // The marker states the omitted count, and its own width changes how much is
  // omitted. Two passes settle it; a third guards a digit-count flip.
  for (let pass = 0; pass < 3; pass++) {
    marker = `\n… [${omitted.toLocaleString('en-US')} characters omitted] …\n`;
    const budget = limit - marker.length;
    if (budget <= 0) return { text: text.slice(0, limit), omitted: text.length - limit };
    headLen = Math.floor(budget * HEAD_SHARE);
    tailLen = budget - headLen;
    const settled = text.length - headLen - tailLen;
    if (settled === omitted) break;
    omitted = settled;
  }
  return { text: text.slice(0, headLen) + marker + text.slice(text.length - tailLen), omitted };
}

/** The clipped text alone, for callers that do not need the omitted count. */
export function clipTerminalOutput(
  text: string,
  limit: number = MAX_TERMINAL_ATTACHMENT_CHARS,
): string {
  return clipTerminalOutputDetailed(text, limit).text;
}

/**
 * What a student is told when a run printed more than can ride along. Shown in
 * their own chat, because otherwise the persona is the only party that knows
 * the output it is reasoning about was cut.
 */
export function outputClippedNotice(omitted: number): string {
  return (
    `That run printed a lot — ${omitted.toLocaleString('en-US')} characters from the middle ` +
    `were left out of what was shared. Re-run with less output if the missing part matters.`
  );
}

/**
 * What a student is told when the editor holds more than can ride along with a
 * turn. It names the actual size, because the previous refusal quoted a limit
 * ("over 2,000 characters") against a number the student never saw.
 */
export function codeTooLongNotice(used: number, limit: number = MAX_CHAT_CODE_CHARS): string {
  return (
    `Your code is ${used.toLocaleString('en-US')} characters; up to ` +
    `${limit.toLocaleString('en-US')} can be shared in a message. ` +
    `Trim it, or ask about one part of it.`
  );
}
