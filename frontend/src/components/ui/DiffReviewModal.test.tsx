import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DiffReviewModal, toggleChoice } from './DiffReviewModal';
import type { ReviewItem } from '../../types';

const items: ReviewItem[] = [
  { id: '1', question: 'Why us?', draft: 'Because', final: 'Because', kind: 'text', choices: [] },
  { id: '2', question: 'Tools', draft: 'Figma', final: 'Figma', kind: 'checkbox', choices: ['Figma', 'Sketch'] },
];

describe('toggleChoice', () => {
  it('adds and removes a choice in a newline list', () => {
    expect(toggleChoice('Figma', 'Sketch')).toBe('Figma\nSketch');
    expect(toggleChoice('Figma\nSketch', 'Figma')).toBe('Sketch');
  });
});

describe('DiffReviewModal', () => {
  it('renders nothing when closed', () => {
    const { container } = render(<DiffReviewModal isOpen={false} onClose={vi.fn()} onSubmit={vi.fn()} items={items} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('submits only the answers the user changed', async () => {
    const onSubmit = vi.fn();
    render(<DiffReviewModal isOpen onClose={vi.fn()} onSubmit={onSubmit} items={items} />);

    const answer = screen.getByRole('textbox', { name: 'Your answer: Why us?' });
    await userEvent.clear(answer);
    await userEvent.type(answer, 'Mission');
    await userEvent.click(screen.getByRole('button', { name: 'Sketch' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save and continue' }));

    expect(onSubmit).toHaveBeenCalledWith({ '1': 'Mission', '2': 'Figma\nSketch' });
  });

  it('cannot be saved when there is nothing to review', () => {
    render(<DiffReviewModal isOpen onClose={vi.fn()} onSubmit={vi.fn()} items={[]} />);
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeDisabled();
  });
});
