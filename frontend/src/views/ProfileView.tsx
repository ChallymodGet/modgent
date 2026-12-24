import { useEffect, useState } from 'react';
import { FileUp, Loader2, Save } from 'lucide-react';
import { useProfile } from '../hooks/useAgent';
import { apiRequest, errorMessage } from '../utils/api';
import { cn } from '../utils/cn';
import type { LearnedAnswer, Profile } from '../types';
import { Button, buttonClasses } from '../components/ui/Button';
import { Input } from '../components/ui/Input';
import { FormCard, LoadingState, SectionHeader } from '../components/ui/Surface';
import { CompaniesCard } from '../components/CompaniesCard';
import { ExtensionCard } from '../components/ExtensionCard';
import { DataCard } from '../components/DataCard';

type InputAttrs = Omit<React.ComponentProps<typeof Input>, 'value' | 'onChange' | 'label'>;
interface FieldSpec<K extends string> extends InputAttrs {
  key: K;
  label: string;
}

type ProfileKey = 'name' | 'email' | 'phone' | 'linkedin_url' | 'portfolio_url' | 'location' | 'country' | 'target_roles' | 'job_search_location' | 'scan_locations' | 'min_match_score';

const CONTACT_FIELDS: FieldSpec<ProfileKey>[] = [
  { key: 'name', label: 'Full Name' },
  { key: 'email', label: 'Email', type: 'email', autoComplete: 'email', autoCapitalize: 'none' },
  { key: 'phone', label: 'Phone', type: 'tel', autoComplete: 'tel' },
  { key: 'linkedin_url', label: 'LinkedIn URL', type: 'url', autoCapitalize: 'none' },
  { key: 'portfolio_url', label: 'Portfolio URL', type: 'url', autoCapitalize: 'none' },
  { key: 'location', label: 'Location (City, State)' },
  { key: 'country', label: 'Country' },
];

const SEARCH_FIELDS: FieldSpec<ProfileKey>[] = [
  { key: 'target_roles', label: 'Target Roles (comma separated)' },
  { key: 'scan_locations', label: 'Only Jobs In (comma separated)', placeholder: 'e.g. Canada, Remote' },
  { key: 'job_search_location', label: 'Browser Search Location' },
  { key: 'min_match_score', label: 'Minimum Match Score (%)', type: 'number', min: 0, max: 100 },
];
// The browser search runs only on your own machine (local mode).
const HOSTED_SEARCH_FIELDS = SEARCH_FIELDS.filter(({ key }) => key !== 'job_search_location');

// Keys match RecurringAnswers in src/api/models.py.
const RECURRING_FIELDS: FieldSpec<string>[] = [
  { key: 'work_authorization', label: 'Work Authorization' },
  { key: 'sponsorship_required', label: 'Require Sponsorship?' },
  { key: 'how_heard', label: 'How did you hear about us?' },
  { key: 'non_compete', label: 'Bound by Non-Compete?' },
  { key: 'willing_to_relocate', label: 'Willing to Relocate?' },
  { key: 'years_experience', label: 'Years of Experience' },
  { key: 'salary_expectation', label: 'Salary Expectation' },
];

function FieldGrid<K extends string>({ fields, values, onChange }: { fields: FieldSpec<K>[]; values: Record<K, unknown>; onChange: (key: K, value: string) => void }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      {fields.map(({ key, label, ...attrs }) => (
        <Input key={key} label={label} value={String(values[key] ?? '')} onChange={(e) => onChange(key, e.target.value)} {...attrs} />
      ))}
    </div>
  );
}

export function ProfileView({ hosted = false, emailDigest = false }: { hosted?: boolean; emailDigest?: boolean }) {
  const { profile, isLoading, updateProfile, uploadCv } = useProfile();
  const [form, setForm] = useState<Profile | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [saveMessage, setSaveMessage] = useState('');

  useEffect(() => {
    if (profile) setForm(profile);
  }, [profile]);

  if (isLoading || !form) return <LoadingState />;

  const searchFields = hosted ? HOSTED_SEARCH_FIELDS : SEARCH_FIELDS;

  const setField = (key: ProfileKey, value: string) => setForm((prev) => prev && { ...prev, [key]: value });
  const setRecurring = (key: string, value: string) =>
    setForm((prev) => prev && { ...prev, recurring_answers: { ...prev.recurring_answers, [key]: value } });

  const handleSave = async () => {
    setIsSaving(true);
    setSaveMessage('');
    try {
      const editable = Object.fromEntries([...CONTACT_FIELDS, ...searchFields].map(({ key }) => [key, form[key]]));
      await updateProfile({
        ...editable,
        min_match_score: Number(form.min_match_score) || 0,
        email_digest: form.email_digest,
        recurring_answers: form.recurring_answers,
      });
      setSaveMessage('Saved.');
    } catch (err) {
      setSaveMessage(errorMessage(err, 'Failed to save.'));
    } finally {
      setIsSaving(false);
    }
  };

  const handleCvUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsUploading(true);
    try {
      await uploadCv(file);
    } catch (err) {
      setSaveMessage(errorMessage(err, 'CV upload failed.'));
    } finally {
      setIsUploading(false);
      e.target.value = '';
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-5 pb-12">
      <SectionHeader title="Profile" description="Your name, contact details, and the answers that repeat on every application." />

      <FormCard title="CV" icon={<FileUp size={15} strokeWidth={1.75} />}>
        {form.has_cv ? (
          <p className="text-sm text-ink-soft">
            <span className="font-medium text-ink">{form.cv_filename}</span>
            {form.cv_uploaded_at && <span> · {new Date(form.cv_uploaded_at).toLocaleString()}</span>}
          </p>
        ) : (
          <p className="text-sm text-warning">Upload a PDF before you run discovery or apply.</p>
        )}
        <label className="inline-block">
          <input type="file" accept="application/pdf" className="hidden" onChange={handleCvUpload} disabled={isUploading} />
          <span className={buttonClasses('primary', 'md', cn('cursor-pointer', isUploading && 'pointer-events-none opacity-50'))}>
            {isUploading ? <Loader2 size={14} className="animate-spin" /> : <FileUp size={14} strokeWidth={1.75} />}
            {form.has_cv ? 'Replace PDF' : 'Upload PDF'}
          </span>
        </label>
      </FormCard>

      <FormCard title="Contact">
        <FieldGrid fields={CONTACT_FIELDS} values={form} onChange={setField} />
      </FormCard>

      <FormCard
        title="Search"
        description="Scans keep only jobs in the places under Only Jobs In. Add Remote to include remote jobs open to anyone. Leave it empty to keep jobs from everywhere."
      >
        <FieldGrid fields={searchFields} values={form} onChange={setField} />
        {hosted && (
          <EmailDigestToggle
            checked={form.email_digest}
            available={emailDigest}
            onChange={(checked) => setForm((prev) => prev && { ...prev, email_digest: checked })}
          />
        )}
      </FormCard>

      <CompaniesCard />

      <ExtensionCard />

      <DataCard hosted={hosted} />

      <FormCard title="Answers that repeat">
        <FieldGrid fields={RECURRING_FIELDS} values={form.recurring_answers} onChange={setRecurring} />
      </FormCard>

      <RememberedAnswers />

      <div className="flex items-center gap-3">
        <Button variant="primary" onClick={handleSave} isLoading={isSaving}>
          <Save size={14} />
          Save Profile
        </Button>
        {saveMessage && <span className="text-sm text-ink-soft">{saveMessage}</span>}
      </div>
    </div>
  );
}

/** Hosted only: the daily scan runs on the server, so only it can send this email. */
export function EmailDigestToggle({ checked, available, onChange }: { checked: boolean; available: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className={cn('flex items-start gap-2.5 text-sm text-ink', !available && 'opacity-60')}>
      <input
        type="checkbox"
        className="mt-0.5 h-4 w-4 accent-accent"
        checked={checked}
        disabled={!available}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        Email me new matches
        <span className="block text-xs text-ink-soft">
          {available
            ? 'After the daily scan, the new jobs that meet your match score are sent to the email above.'
            : "Email isn't set up on this site yet."}
        </span>
      </span>
    </label>
  );
}

function RememberedAnswers() {
  const [items, setItems] = useState<LearnedAnswer[]>([]);

  useEffect(() => {
    apiRequest<LearnedAnswer[]>('GET', '/learned-answers')
      .then(setItems)
      .catch(() => setItems([]));
  }, []);

  const forget = async (id: number) => {
    await apiRequest('DELETE', `/learned-answers/${id}`);
    setItems((current) => current.filter((item) => item.id !== id));
  };

  return (
    <FormCard
      title="Remembered answers"
      description="When you fill a blank the agent left empty, that answer is saved here and typed in the next time the same question appears."
    >
      {items.length === 0 ? (
        <p className="text-xs text-ink-faint">Nothing saved yet.</p>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((item) => (
            <li key={item.id} className="flex items-start justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="text-sm text-ink">{item.question}</p>
                <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-ink-soft">{item.answer}</p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => forget(item.id)}>
                Forget
              </Button>
            </li>
          ))}
        </ul>
      )}
    </FormCard>
  );
}
