import type { ReviewItem } from '../types';

export const isCoverLetter = (question: string) => /cover letter/i.test(question);

/** Raw row from GET /automation/apply/{job_id}/questions. */
export interface ApiAnswer {
  answer_id: number;
  question?: string;
  draft_answer: string;
  final_answer?: string | null;
  remembered?: boolean;
  choices?: string | null;
  kind?: string | null;
}

/** Turns API answer rows into review items, cover letter first. */
export function toReviewItems(answers: ApiAnswer[]): ReviewItem[] {
  const items = answers.map((a) => {
    const choices = String(a.choices || '')
      .split('\n')
      .map((choice) => choice.trim())
      .filter(Boolean);
    const question = String(a.question || '');
    const kind = a.kind || (/select all that apply/i.test(question) ? 'checkbox' : choices.length ? 'select' : 'text');
    return {
      id: String(a.answer_id),
      question,
      draft: a.draft_answer,
      final: a.final_answer || a.draft_answer,
      remembered: Boolean(a.remembered),
      choices,
      kind,
    };
  });
  const rank = (item: ReviewItem) => (isCoverLetter(item.question) ? 0 : 1);
  return items.sort((a, b) => rank(a) - rank(b));
}

/** Answers to send back: what the user edited, else the draft as filled. */
export function finalAnswersPayload(items: ReviewItem[], edited: Record<string, string>) {
  return items.map((item) => ({
    answer_id: Number(item.id),
    final_answer: edited[item.id] !== undefined ? edited[item.id] : item.draft,
  }));
}
