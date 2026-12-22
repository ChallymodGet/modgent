import { describe, expect, it } from 'vitest';
import { finalAnswersPayload, toReviewItems } from './review';

describe('toReviewItems', () => {
  const items = toReviewItems([
    { answer_id: 1, question: 'Why us?', draft_answer: 'Because' },
    { answer_id: 2, question: 'Cover letter', draft_answer: 'Dear team', final_answer: 'Dear hiring team' },
    { answer_id: 3, question: 'Visa?', draft_answer: 'No', choices: 'Yes\n No \n\n' },
    { answer_id: 4, question: 'Tools (select all that apply)', draft_answer: '' },
  ]);

  it('puts the cover letter first', () => {
    expect(items[0]).toMatchObject({ id: '2', final: 'Dear hiring team' });
  });

  it('splits and trims choices and infers the kind', () => {
    const byId = Object.fromEntries(items.map((item) => [item.id, item]));
    expect(byId['3']).toMatchObject({ choices: ['Yes', 'No'], kind: 'select' });
    expect(byId['4'].kind).toBe('checkbox');
    expect(byId['1']).toMatchObject({ kind: 'text', final: 'Because', remembered: false });
  });
});

describe('finalAnswersPayload', () => {
  it('sends edits where made and the draft everywhere else', () => {
    const items = toReviewItems([
      { answer_id: 1, question: 'A', draft_answer: 'draft A' },
      { answer_id: 2, question: 'B', draft_answer: 'draft B' },
    ]);
    expect(finalAnswersPayload(items, { '2': '' })).toEqual([
      { answer_id: 1, final_answer: 'draft A' },
      { answer_id: 2, final_answer: '' },
    ]);
  });
});
