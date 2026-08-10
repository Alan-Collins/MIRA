// Undoing a criterion removal in the objective edit form.
//
// Removing a row drops it *and its criterion_uid*, and the uid is the criterion's
// identity everywhere else in MIRA. So re-typing the label is not an undo: on save the
// original is still deleted (with the students' evidence recorded against it) and a
// brand-new criterion is minted in its place. Putting the original row back — uid and
// all — is the only thing that actually reverts the removal.

/** Splice removed criteria back into the edited list, at the positions they held.
 *
 * `loadedOrder` is the criterion_uids as the form loaded them, which is what says where
 * a restored row belongs. Rows added during the edit carry no uid and so cannot anchor
 * a position; a restored criterion goes back among its loaded siblings rather than
 * after whatever was appended. A uid the loaded order does not know about is appended,
 * since there is nothing to place it relative to. */
export function restoreRemovedCriteria<T extends { criterion_uid?: string }>(
  current: T[],
  loadedOrder: string[],
  restored: T[],
): T[] {
  if (restored.length === 0) return current;
  const result = [...current];
  // Insert in loaded order, so a batch of restores keeps its relative order and each
  // one can anchor off the ones already put back.
  const ordered = [...restored].sort(
    (a, b) => loadedOrder.indexOf(a.criterion_uid ?? '') - loadedOrder.indexOf(b.criterion_uid ?? ''),
  );
  for (const row of ordered) {
    const position = loadedOrder.indexOf(row.criterion_uid ?? '');
    if (position === -1) {
      result.push(row);
      continue;
    }
    const preceding = new Set(loadedOrder.slice(0, position));
    let insertAt = 0;
    result.forEach((existing, index) => {
      if (existing.criterion_uid && preceding.has(existing.criterion_uid)) {
        insertAt = index + 1;
      }
    });
    result.splice(insertAt, 0, row);
  }
  return result;
}
