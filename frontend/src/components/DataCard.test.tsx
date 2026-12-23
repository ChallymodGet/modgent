import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DataCard } from './DataCard';

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('DataCard', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('deletes only after DELETE is typed', async () => {
    const fetchMock = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', fetchMock);
    const onDeleted = vi.fn();
    render(<DataCard hosted onDeleted={onDeleted} />);

    const button = screen.getByRole('button', { name: 'Delete my data' });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText('Type DELETE to confirm'), 'delete');
    expect(button).toBeDisabled();
    await userEvent.clear(screen.getByLabelText('Type DELETE to confirm'));
    await userEvent.type(screen.getByLabelText('Type DELETE to confirm'), 'DELETE');
    await userEvent.click(button);

    expect(fetchMock).toHaveBeenCalledWith('/account', expect.objectContaining({ method: 'DELETE', body: JSON.stringify({ confirm: 'DELETE' }) }));
    expect(onDeleted).toHaveBeenCalled();
  });

  it('downloads the export as a file', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ profile: { name: 'Ada' } })));
    const created = vi.fn(() => 'blob:x');
    vi.stubGlobal('URL', { ...URL, createObjectURL: created, revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    render(<DataCard hosted={false} />);

    await userEvent.click(screen.getByRole('button', { name: 'Download my data' }));
    expect(created).toHaveBeenCalled();
    expect(click).toHaveBeenCalled();
    // Locally there's no account to delete.
    expect(screen.queryByRole('button', { name: 'Delete my data' })).not.toBeInTheDocument();
  });

  it('shows the server error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ detail: 'Too many exports for now. Try again in 5 minutes.' }, 429)));
    render(<DataCard hosted />);
    await userEvent.click(screen.getByRole('button', { name: 'Download my data' }));
    expect(await screen.findByText('Too many exports for now. Try again in 5 minutes.')).toBeInTheDocument();
  });
});
