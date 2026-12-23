import { useEffect, useState } from 'react';
import { FileText } from 'lucide-react';
import { cn } from '../../utils/cn';
import { isCoverLetter } from '../../utils/review';
import type { ReviewItem } from '../../types';
import { Button } from './Button';
import { Dialog, Panel } from './Dialog';
import { Select } from './Input';

interface DiffReviewModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (finalAnswers: Record<string, string>) => void | Promise<void>;
  items: ReviewItem[];
}

/** Toggles a choice in a newline-joined multi-select answer. */
export function toggleChoice(current: string, choice: string): string {
  const picked = new Set(current.split('\n').map((part) => part.trim()).filter(Boolean));
  if (picked.has(choice)) picked.delete(choice);
  else picked.add(choice);
  return [...picked].join('\n');
}

function ChoiceEditor({ item, value, onChange }: { item: ReviewItem; value: string; onChange: (value: string) => void }) {
  const choices = item.choices ?? [];
  const multiple = item.kind === 'checkbox';
  const picked = new Set((multiple ? value.split('\n') : [value]).map((part) => part.trim()).filter(Boolean));

  return (
    <Panel caption={multiple ? 'Select all that apply' : 'Options from the form'}>
      {multiple || choices.length <= 8 ? (
        <div className="flex flex-wrap gap-2">
          {choices.map((choice) => (
            <button
              key={choice}
              type="button"
              aria-pressed={picked.has(choice)}
              onClick={() => onChange(multiple ? toggleChoice(value, choice) : choice)}
              className={cn(
                'rounded-lg border px-3 py-2 text-left text-sm sm:px-2.5 sm:py-1 sm:text-xs',
                picked.has(choice) ? 'border-accent bg-accent/10 text-accent' : 'border-line text-ink-soft hover:text-ink'
              )}
            >
              {choice}
            </button>
          ))}
        </div>
      ) : (
        <Select className="w-full py-2" value={value} onChange={(event) => onChange(event.target.value)} options={choices} placeholder="Select..." />
      )}
    </Panel>
  );
}

function ReviewQuestion({ item, value, onChange }: { item: ReviewItem; value: string; onChange: (value: string) => void }) {
  return (
    <div className="space-y-2">
      <div className="flex items-start gap-2">
        <FileText size={14} strokeWidth={1.75} className="mt-0.5 shrink-0 text-ink-faint" />
        <span className="text-sm font-medium text-ink">{item.question}</span>
      </div>
      <Panel caption={item.remembered ? 'Remembered' : 'Draft'} muted>
        <p className="whitespace-pre-wrap text-sm leading-relaxed text-ink-soft">{item.draft || 'Nothing selected yet'}</p>
      </Panel>
      {item.choices?.length ? (
        <ChoiceEditor item={item} value={value} onChange={onChange} />
      ) : (
        <Panel caption="Your version">
          <textarea
            aria-label={`Your answer: ${item.question}`}
            className={cn('w-full resize-y bg-transparent text-sm leading-relaxed text-ink outline-none', isCoverLetter(item.question) ? 'min-h-72' : 'h-28 resize-none')}
            value={value}
            onChange={(event) => onChange(event.target.value)}
          />
        </Panel>
      )}
    </div>
  );
}

export const DiffReviewModal = ({ isOpen, onClose, onSubmit, items }: DiffReviewModalProps) => {
  const [edited, setEdited] = useState<Record<string, string>>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (isOpen) setEdited({});
  }, [isOpen, items]);

  if (!isOpen) return null;

  const handleSubmit = async () => {
    setIsSubmitting(true);
    try {
      await onSubmit(edited);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Dialog
      title="Review drafted answers"
      description="The draft is what was filled on the form. Dropdowns list the site's options, and questions that say select all that apply can take more than one. The cover letter is at the top. Saving attaches it and continues. The agent never clicks Submit."
      onClose={onClose}
      closeLabel="Close review"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} className="max-sm:flex-1">
            Cancel
          </Button>
          <Button variant="primary" onClick={handleSubmit} disabled={items.length === 0} isLoading={isSubmitting} className="max-sm:flex-2">
            Save and continue
          </Button>
        </>
      }
    >
      {items.length === 0 ? (
        <p className="py-10 text-center text-sm text-ink-soft">No open-ended questions were found on this form.</p>
      ) : (
        items.map((item) => (
          <ReviewQuestion
            key={item.id}
            item={item}
            value={edited[item.id] ?? item.final ?? item.draft ?? ''}
            onChange={(value) => setEdited((prev) => ({ ...prev, [item.id]: value }))}
          />
        ))
      )}
    </Dialog>
  );
};
