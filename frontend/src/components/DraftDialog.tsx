import { useState } from 'react';
import { Copy, Check } from 'lucide-react';
import { apiRequest, errorMessage } from '../utils/api';
import type { DraftReply, DraftStatus, Job } from '../types';
import { Button } from './ui/Button';
import { Dialog, Panel } from './ui/Dialog';
import { Input } from './ui/Input';

interface DraftDialogProps {
  job: Job;
  status: DraftStatus;
  onStatus: (status: DraftStatus) => void;
  onClose: () => void;
}

/** "N of 10 drafts used today", or nothing for local (free) drafting. */
export function usageLabel(status: DraftStatus): string | null {
  if (status.daily_limit === null) return null;
  return `${status.used_today} of ${status.daily_limit} drafts used today`;
}

/**
 * Drafts a cover letter or an answer for one job, to edit and copy into the
 * application. Nothing is sent anywhere: the user pastes it and submits.
 */
export function DraftDialog({ job, status, onStatus, onClose }: DraftDialogProps) {
  const [question, setQuestion] = useState('');
  const [text, setText] = useState('');
  const [label, setLabel] = useState('');
  const [working, setWorking] = useState<'letter' | 'answer' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const run = async (kind: 'letter' | 'answer') => {
    setWorking(kind);
    setError(null);
    setCopied(false);
    try {
      const reply =
        kind === 'letter'
          ? await apiRequest<DraftReply>('POST', '/drafts/cover-letter', { body: { job_id: job.job_id } })
          : await apiRequest<DraftReply>('POST', '/drafts/answer', { body: { job_id: job.job_id, question: question.trim() } });
      setText(reply.text);
      setLabel(kind === 'letter' ? 'Cover letter' : question.trim());
      onStatus(reply.status);
    } catch (err) {
      setError(errorMessage(err, 'Could not draft that.'));
    } finally {
      setWorking(null);
    }
  };

  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
  };

  const usage = usageLabel(status);
  const blocked = !status.enabled;

  return (
    <Dialog
      title={`Draft for ${job.title} at ${job.company}`}
      description="Drafts use only facts from your CV. Read and edit every draft, then paste it into the application yourself. ModGent never submits."
      onClose={onClose}
      closeLabel="Close drafts"
      footer={
        <>
          {usage && <span className="mr-auto self-center text-xs text-ink-faint">{usage}</span>}
          <Button variant="ghost" onClick={onClose}>
            Done
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Button variant="secondary" onClick={() => run('letter')} isLoading={working === 'letter'} disabled={blocked || working !== null}>
          Draft a cover letter
        </Button>
        <form
          className="flex flex-col gap-2 sm:flex-row sm:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            run('answer');
          }}
        >
          <div className="flex-1">
            <Input label="Or a question from the application" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Why do you want to work here?" maxLength={500} />
          </div>
          <Button type="submit" variant="secondary" isLoading={working === 'answer'} disabled={blocked || working !== null || question.trim().length < 3}>
            Draft an answer
          </Button>
        </form>
        {(error || (blocked && status.reason)) && <p className="text-sm text-danger">{error || status.reason}</p>}
      </div>

      {text && (
        <Panel caption={label}>
          <textarea
            aria-label="Draft"
            className="min-h-60 w-full resize-y bg-transparent text-sm leading-relaxed text-ink outline-none"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <div className="mt-2 flex justify-end">
            <Button variant="ghost" size="sm" onClick={copy}>
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? 'Copied' : 'Copy'}
            </Button>
          </div>
        </Panel>
      )}
    </Dialog>
  );
}
