import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { EmailDigestToggle } from './ProfileView';

describe('EmailDigestToggle', () => {
  it('turns the email on', () => {
    const onChange = vi.fn();
    render(<EmailDigestToggle checked={false} available onChange={onChange} />);
    fireEvent.click(screen.getByRole('checkbox', { name: /email me new matches/i }));
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it('is disabled until the site can send email', () => {
    render(<EmailDigestToggle checked={false} available={false} onChange={() => {}} />);
    expect(screen.getByRole('checkbox')).toBeDisabled();
    expect(screen.getByText(/isn't set up on this site yet/)).toBeInTheDocument();
  });
});
