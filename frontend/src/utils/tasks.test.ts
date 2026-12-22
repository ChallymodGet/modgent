import { describe, expect, it } from 'vitest';
import { isFinished, isRunningDiscovery, newestFirst, parseProgress, taskSummary, taskTime, taskTone } from './tasks';
import type { Task } from '../types';

const task = (overrides: Partial<Task>): Task => ({ task_id: 't', task_type: 'apply', status: 'running', ...overrides });

describe('parseProgress', () => {
  it('reads the JSON a task stores', () => {
    expect(parseProgress('{"phase":"needs_you","found":3}')).toEqual({ phase: 'needs_you', found: 3 });
  });

  it.each([undefined, null, '', 'not json', '42', 7])('returns null for %p', (raw) => {
    expect(parseProgress(raw)).toBeNull();
  });
});

describe('task helpers', () => {
  it('knows when a task is finished', () => {
    expect(isFinished({ status: 'completed' })).toBe(true);
    expect(isFinished({ status: 'failed' })).toBe(true);
    expect(isFinished({ status: 'running' })).toBe(false);
  });

  it('only treats a running discovery as scanning', () => {
    expect(isRunningDiscovery(task({ task_type: 'discovery' }))).toBe(true);
    expect(isRunningDiscovery(task({ task_type: 'apply' }))).toBe(false);
    expect(isRunningDiscovery(task({ task_type: 'discovery', status: 'completed' }))).toBe(false);
    expect(isRunningDiscovery(undefined)).toBe(false);
  });

  it('picks a tone from status, then type', () => {
    expect(taskTone(task({ status: 'failed' }))).toBe('error');
    expect(taskTone(task({ status: 'completed' }))).toBe('success');
    expect(taskTone(task({ task_type: 'discovery' }))).toBe('info');
    expect(taskTone(task({}))).toBe('ai');
  });

  it('summarises a task with its result when there is one', () => {
    expect(taskSummary(task({ result: 'Saved 2' }))).toBe('apply · running · Saved 2');
    expect(taskSummary(task({}))).toBe('apply · running');
  });

  it('sorts newest first, falling back to updated_at', () => {
    const a = task({ task_id: 'a', created_at: '2026-01-01T00:00:00Z' });
    const b = task({ task_id: 'b', updated_at: '2026-03-01T00:00:00Z' });
    expect(taskTime(b)).toBe('2026-03-01T00:00:00Z');
    expect([a, b].sort(newestFirst).map((t) => t.task_id)).toEqual(['b', 'a']);
  });
});
