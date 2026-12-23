import { useState, type FormEvent } from 'react';
import { Building2, Plus } from 'lucide-react';
import { useCompanies } from '../hooks/useAgent';
import { errorMessage } from '../utils/api';
import { Button } from './ui/Button';
import { Input } from './ui/Input';
import { FormCard } from './ui/Surface';

/** The company careers boards a scan reads, added by pasting a careers-page link. */
export function CompaniesCard() {
  const { companies, sources, isLoading, addCompany, removeCompany } = useCompanies();
  const [url, setUrl] = useState('');
  const [isAdding, setIsAdding] = useState(false);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);

  const boardNames = sources?.boards.map((board) => board.label).join(', ');
  const feedNames = sources?.feeds.map((feed) => feed.label).join(', ');

  const handleAdd = async (event: FormEvent) => {
    event.preventDefault();
    if (!url.trim()) return;
    setIsAdding(true);
    setMessage(null);
    try {
      const added = await addCompany(url.trim());
      setUrl('');
      const open = added.open_jobs != null ? ` · ${added.open_jobs} open job${added.open_jobs === 1 ? '' : 's'}` : '';
      setMessage({ text: `Added ${added.name}${open}.` });
    } catch (err) {
      setMessage({ text: errorMessage(err, 'Could not add that company.'), error: true });
    } finally {
      setIsAdding(false);
    }
  };

  const handleRemove = async (id: number) => {
    try {
      await removeCompany(id);
    } catch (err) {
      setMessage({ text: errorMessage(err, 'Could not remove that company.'), error: true });
    }
  };

  return (
    <FormCard
      title="Companies to watch"
      icon={<Building2 size={15} strokeWidth={1.75} />}
      description={
        'Paste a company\u2019s careers-page link. Each scan reads its open jobs and keeps the ones that match your CV.' +
        (boardNames ? ` Works with ${boardNames}.` : '') +
        (feedNames ? ` Every scan also searches ${feedNames} for your target roles.` : '')
      }
    >
      <form onSubmit={handleAdd} className="flex items-end gap-2">
        <Input
          label="Careers page link"
          type="url"
          inputMode="url"
          autoCapitalize="none"
          placeholder="https://boards.greenhouse.io/company"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <Button type="submit" variant="primary" isLoading={isAdding} disabled={!url.trim()} className="shrink-0">
          <Plus size={14} />
          Add
        </Button>
      </form>
      {message && <p className={message.error ? 'text-sm text-danger' : 'text-sm text-ink-soft'}>{message.text}</p>}

      {isLoading ? null : companies.length === 0 ? (
        <p className="text-xs text-ink-faint">No companies yet. Scans still search the job feeds.</p>
      ) : (
        <ul className="divide-y divide-line">
          {companies.map((company) => (
            <li key={company.id} className="flex items-center justify-between gap-3 py-2.5">
              <div className="min-w-0">
                <p className="truncate text-sm text-ink">{company.name}</p>
                <p className="truncate text-xs text-ink-faint">
                  {company.provider_label} · {company.slug}
                </p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => handleRemove(company.id)} aria-label={`Stop watching ${company.name}`}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
    </FormCard>
  );
}
