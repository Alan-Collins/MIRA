// Collapsed-header summary for one TA office-hours topic.
//
// A TA topic's editor is tall — a question, the whole objective/criteria tree
// and a variable-length answer list — so the exercise form collapses topics to a
// single header row. The header has to say enough for a manager to tell topics
// apart and spot an unfinished one without expanding it.

type SummarizableTopic = {
  question: string;
  objective_references?: { objective_slug: string; criterion_uids: string[] }[];
  expected_answers?: string[];
};

export type TaTopicSummary = {
  /** First non-blank line of the question, '…'-suffixed when more follows. */
  headline: string;
  objectiveCount: number;
  answerCount: number;
  /** Pieces still to fill in, in the order they appear in the editor. */
  missing: string[];
};

export function summarizeTaTopic(topic: SummarizableTopic): TaTopicSummary {
  const lines = (topic.question ?? '').split('\n');
  const firstIndex = lines.findIndex((line) => line.trim() !== '');
  const firstLine = firstIndex === -1 ? '' : lines[firstIndex].trim();
  // Only flag truncation when the dropped lines carry actual content — trailing
  // blank lines shouldn't make a one-line question look longer than it is.
  const hasMore = firstIndex !== -1 && lines.slice(firstIndex + 1).some((line) => line.trim() !== '');

  const objectiveCount = (topic.objective_references ?? []).length;
  const answerCount = (topic.expected_answers ?? []).filter((a) => a.trim() !== '').length;

  const missing: string[] = [];
  if (firstLine === '') missing.push('question');
  if (objectiveCount === 0) missing.push('objectives');
  if (answerCount === 0) missing.push('expected answers');

  return { headline: hasMore ? `${firstLine}…` : firstLine, objectiveCount, answerCount, missing };
}
