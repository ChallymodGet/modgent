import { useState } from 'react';
import { Database, Download } from 'lucide-react';
import { apiRequest, errorMessage } from '../utils/api';
import { Button } from './ui/Button';
import { Input } from './ui/Input';
import { FormCard } from './ui/Surface';

/** Saves a value as a JSON file in the user's downloads. */
function downloadJson(data: unknown, filename: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/**
 * Download everything ModGent stores for you, or delete it. Deleting exists
 * only when hosted: a local install's data is the files on that computer.
 */
export function DataCard({ hosted, onDeleted = () => window.location.reload() }: { hosted: boolean; onDeleted?: () => void }) {
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState<'export' | 'delete' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const exportData = async () => {
    setBusy('export');
    setError(null);
    try {
      downloadJson(await apiRequest('GET', '/account/export'), 'modgent-data.json');
    } catch (err) {
      setError(errorMessage(err, 'Could not export your data.'));
    } finally {
      setBusy(null);
    }
  };

  const deleteData = async () => {
    setBusy('delete');
    setError(null);
    try {
      await apiRequest('DELETE', '/account', { body: { confirm } });
      onDeleted();
    } catch (err) {
      setError(errorMessage(err, 'Could not delete your data.'));
      setBusy(null);
    }
  };

  return (
    <FormCard
      title="Your data"
      icon={<Database size={15} strokeWidth={1.75} />}
      description={
        hosted ? (
          <>
            Download everything ModGent stores for you, or delete it. See the <a className="underline" href="/privacy.html" target="_blank" rel="noopener noreferrer">privacy notice</a>.
          </>
        ) : (
          'Download everything ModGent stores for you. On this computer, your data is the jobs.db file and the data/cv folder.'
        )
      }
    >
      <div>
        <Button variant="secondary" onClick={exportData} isLoading={busy === 'export'} disabled={busy !== null}>
          <Download size={14} />
          Download my data
        </Button>
      </div>

      {hosted && (
        <div className="space-y-2 rounded-xl border border-line p-3">
          <p className="text-sm text-ink">Delete my data</p>
          <p className="text-xs text-ink-soft">
            Deletes your profile, CV, jobs, answers, watched companies and extension connection. It can't be undone. Your sign-in account stays, and signing in again starts an empty profile.
          </p>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Input label="Type DELETE to confirm" value={confirm} onChange={(event) => setConfirm(event.target.value)} autoComplete="off" />
            </div>
            <Button variant="danger" onClick={deleteData} isLoading={busy === 'delete'} disabled={confirm !== 'DELETE' || busy !== null}>
              Delete my data
            </Button>
          </div>
        </div>
      )}
      {error && <p className="text-sm text-danger">{error}</p>}
    </FormCard>
  );
}
