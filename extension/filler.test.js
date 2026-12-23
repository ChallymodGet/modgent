// Runs under the frontend's Vitest (frontend/vitest.config.ts), in jsdom.
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import table from './field-cases.json';

let filler;

// jsdom has no DataTransfer and only accepts a real FileList on input.files.
class FakeDataTransfer {
  constructor() {
    const files = [];
    this.files = files;
    this.items = { add: (file) => files.push(file) };
  }
}

beforeAll(async () => {
  globalThis.__MODGENT_NO_LAYOUT__ = true; // jsdom has no layout, so nothing would count as visible.
  globalThis.DataTransfer = FakeDataTransfer;
  const stored = new WeakMap();
  Object.defineProperty(HTMLInputElement.prototype, 'files', {
    configurable: true,
    get() {
      return stored.get(this) || [];
    },
    set(value) {
      stored.set(this, value);
    },
  });
  await import('./filler.js');
  filler = globalThis.ModGentFiller;
});

const data = { ...table.data, cv: { name: 'Ada CV.pdf', base64: btoa('%PDF-1.4 test') } };

describe('rules match the local agent', () => {
  it.each(table.cases)('$field', (testCase) => {
    expect(filler.rules.desiredValue(testCase.field, table.data)).toBe(testCase.expect);
    if (testCase.upload) expect(filler.rules.matchFieldToValue(testCase.field, table.data.contact)).toBe(filler.rules.UPLOAD_CV);
  });
});

function page(html) {
  document.body.innerHTML = html;
  const form = document.querySelector('form');
  const submitted = vi.fn((event) => event.preventDefault());
  form?.addEventListener('submit', submitted);
  const clicks = vi.fn();
  document.querySelectorAll('button, input[type="submit"]').forEach((button) => button.addEventListener('click', clicks));
  return { form, submitted, clicks };
}

const APPLICATION = `
  <form>
    <label for="first">First name *</label><input id="first" name="first_name" required>
    <label for="last">Last name *</label><input id="last" name="last_name" required>
    <label for="email">Email *</label><input id="email" type="email" required>
    <label for="phone">Phone</label><input id="phone" type="tel" value="+1 555 0100">
    <label for="resume">Resume/CV *</label><input id="resume" type="file" accept=".pdf" required>
    <label for="country">Country *</label>
    <select id="country" required><option value="">Select...</option><option value="uk">United Kingdom</option><option value="us">United States</option></select>
    <fieldset><legend>Are you legally authorized to work in the UK? *</legend>
      <label><input type="radio" name="auth" value="1" required> Yes</label>
      <label><input type="radio" name="auth" value="0"> No</label>
    </fieldset>
    <fieldset><legend>Gender</legend>
      <label><input type="radio" name="gender" value="f"> Female</label>
      <label><input type="radio" name="gender" value="m"> Male</label>
    </fieldset>
    <label for="why">Why do you want to work here? *</label><textarea id="why" required></textarea>
    <label for="notice">What is your notice period?</label><input id="notice">
    <label for="team">Preferred team *</label><input id="team" role="combobox" aria-autocomplete="list" required>
    <button type="submit">Submit application</button>
  </form>`;

describe('fill', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('fills what it knows, keeps what is there, and never submits', () => {
    const { submitted, clicks } = page(APPLICATION);
    const result = filler.fill(data);

    expect(document.getElementById('first').value).toBe('Ada');
    expect(document.getElementById('last').value).toBe('Lovelace');
    expect(document.getElementById('email').value).toBe('ada@example.com');
    expect(document.getElementById('phone').value).toBe('+1 555 0100'); // already typed: kept
    expect(document.getElementById('notice').value).toBe('One month'); // a remembered answer
    expect(document.getElementById('country').value).toBe('uk');
    expect(document.querySelector('input[name="auth"][value="1"]').checked).toBe(true);
    expect([...document.querySelectorAll('input[name="gender"]')].some((radio) => radio.checked)).toBe(false);

    const resume = document.getElementById('resume');
    expect(resume.files).toHaveLength(1);
    expect(resume.files[0].name).toBe('Ada CV.pdf');

    expect(result.needsYou).toEqual(expect.arrayContaining([
      expect.stringContaining('why do you want to work here'),
      expect.stringContaining('preferred team'),
    ]));
    expect(document.getElementById('why').getAttribute('data-modgent')).toBe('needs-you');
    expect(document.getElementById('email').getAttribute('data-modgent')).toBe('filled');

    expect(submitted).not.toHaveBeenCalled();
    expect(clicks).not.toHaveBeenCalled();
  });

  it('tells frameworks about the change, as typing would', () => {
    page('<form><label for="e">Email</label><input id="e" type="email"></form>');
    const seen = [];
    const input = document.getElementById('e');
    input.addEventListener('input', () => seen.push('input'));
    input.addEventListener('change', () => seen.push('change'));
    filler.fill(data);
    expect(seen).toEqual(['input', 'change']);
  });

  it('reports the missing CV instead of attaching nothing', () => {
    page('<form><label for="r">Resume *</label><input id="r" type="file" required></form>');
    const result = filler.fill({ ...data, cv: null });
    expect(result.needsYou[0]).toContain('no CV uploaded');
  });

  it('clears its old marks when run again', () => {
    page('<form><label for="w">Why us? *</label><textarea id="w" required></textarea></form>');
    filler.fill(data);
    document.getElementById('w').value = 'Because';
    filler.fill(data);
    expect(document.getElementById('w').hasAttribute('data-modgent')).toBe(false);
  });
});

describe('harvest', () => {
  it('returns only answers the user gave where the filler had none', () => {
    page(APPLICATION);
    filler.fill(data);
    document.getElementById('why').value = 'I love the product.';
    document.querySelector('input[name="gender"][value="f"]').checked = true;

    const items = filler.harvest(data);
    expect(items).toEqual([{ question: expect.stringContaining('why do you want to work here'), answer: 'I love the product.' }]);
  });

  it('keeps an answer the user changed after the filler set it', () => {
    page('<form><label for="n">What is your notice period?</label><input id="n"></form>');
    filler.fill(data);
    const input = document.getElementById('n');
    input.value = 'Two weeks';
    // A remembered answer exists for this question, so it is not offered again.
    expect(filler.harvest(data)).toEqual([]);
    expect(filler.harvest({ ...data, learned: {} })).toEqual([{ question: 'what is your notice period?', answer: 'Two weeks' }]);
  });
});
