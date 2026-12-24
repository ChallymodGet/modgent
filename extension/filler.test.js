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

  it('fills what it knows, keeps what is there, and never submits', async () => {
    const { submitted, clicks } = page(APPLICATION);
    const result = await filler.fill(data);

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
      'Why do you want to work here?',
      'Preferred team',
    ]));
    expect(document.getElementById('why').getAttribute('data-modgent')).toBe('needs-you');
    expect(document.getElementById('email').getAttribute('data-modgent')).toBe('filled');

    expect(submitted).not.toHaveBeenCalled();
    expect(clicks).not.toHaveBeenCalled();
  });

  it('tells frameworks about the change, as typing would', async () => {
    page('<form><label for="e">Email</label><input id="e" type="email"></form>');
    const seen = [];
    const input = document.getElementById('e');
    input.addEventListener('input', () => seen.push('input'));
    input.addEventListener('change', () => seen.push('change'));
    await filler.fill(data);
    expect(seen).toEqual(['input', 'change']);
  });

  it('lists fields by their visible label, not by every clue it matched on', async () => {
    page(`<form>
      <div><label for="question_8885539006">Can you briefly summarize your experience?*</label>
        <textarea id="question_8885539006" name="question_8885539006" required></textarea></div>
      <div><label for="phone">Phone*</label>
        <div><span>Nigeria +234</span><ul><li>Afghanistan+93</li><li>Albania+355</li></ul></div>
        <input id="phone" name="phone" type="tel"></div>
    </form>`);
    const result = await filler.fill(data);
    expect(result.needsYou).toEqual(['Can you briefly summarize your experience?']);
    expect(result.filled).toEqual(['Phone']);
  });

  it('reports the missing CV instead of attaching nothing', async () => {
    page('<form><label for="r">Resume *</label><input id="r" type="file" required></form>');
    const result = await filler.fill({ ...data, cv: null });
    expect(result.needsYou[0]).toContain('no CV uploaded');
  });

  it('clears its old marks when run again', async () => {
    page('<form><label for="w">Why us? *</label><textarea id="w" required></textarea></form>');
    await filler.fill(data);
    document.getElementById('w').value = 'Because';
    await filler.fill(data);
    expect(document.getElementById('w').hasAttribute('data-modgent')).toBe(false);
  });
});

/**
 * A stand-in for react-select, as Greenhouse uses: a combobox input whose
 * options appear in a listbox when opened (or, if searchable, once typed into)
 * and whose choice shows in a single-value element.
 */
function dropdown(id, label, options, { searchable = false, required = true } = {}) {
  return `<div class="select__container">
    <label for="${id}">${label}${required ? ' *' : ''}</label>
    <div class="select__control"><div class="select__value-container">
      <div class="select__placeholder">Select...</div>
      <input id="${id}" role="combobox" aria-autocomplete="list" aria-controls="${id}-list" ${required ? 'aria-required="true"' : ''}
        data-options="${options.join('|')}" data-searchable="${searchable}">
    </div></div>
    <div id="${id}-list" role="listbox"></div>
    <input ${required ? 'required' : ''} tabindex="-1" aria-hidden="true" value="">
  </div>`;
}

function wireDropdowns() {
  document.querySelectorAll('[role="combobox"][data-options]').forEach((input) => {
    const list = document.getElementById(input.getAttribute('aria-controls'));
    const shell = input.closest('.select__container');
    const render = (filter) => {
      list.innerHTML = '';
      input.dataset.options.split('|')
        .filter((text) => text.toLowerCase().includes(filter.toLowerCase()))
        .forEach((text) => {
          const option = document.createElement('div');
          option.setAttribute('role', 'option');
          option.className = 'select__option';
          option.textContent = text;
          option.addEventListener('click', () => {
            shell.querySelector('.select__placeholder')?.remove();
            const chosen = document.createElement('div');
            chosen.className = 'select__single-value';
            chosen.textContent = text;
            input.before(chosen);
            input.value = '';
            list.innerHTML = '';
          });
          list.append(option);
        });
    };
    // Like Greenhouse: the list opens on the key's release, not its press.
    input.addEventListener('keyup', (event) => {
      if (event.key === 'ArrowDown' && input.dataset.searchable !== 'true') render('');
      if (event.key === 'Escape') list.innerHTML = '';
    });
    input.addEventListener('input', () => setTimeout(() => render(input.value), 150)); // a search that answers later
  });
}

describe('fill: other application systems', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('reads Lever questions written above their fields', async () => {
    // Lever: no label links a question to its field; "✱" marks required ones.
    const question = (text, field) => `
      <li class="application-question custom-question"><div>
        <div class="application-label"><div class="text">${text}<span class="required">✱</span></div></div>
        <div class="application-field">${field}</div>
      </div></li>`;
    const { clicks } = page(`<form><ul>
      <li class="application-question resume"><label>
        <div class="application-label">Resume/CV <span class="required">✱</span></div>
        <div class="application-field"><a href="#"><span class="default-label">ATTACH RESUME/CV</span>
          <input id="resume-upload-input" name="resume" type="file"></a>
          <span class="resume-upload-working">Analyzing resume...</span></div>
      </label></li>
      ${question('Are you legally authorized to work in the country for which you are applying?', `
        <ul data-qa="multiple-choice">
          <li><label><input type="radio" name="cards[a][field0]" value="Yes" required><span>Yes</span></label></li>
          <li><label><input type="radio" name="cards[a][field0]" value="No" required><span>No</span></label></li>
        </ul>`)}
      ${question('Please tell us how you heard about this opportunity.', `
        <select name="cards[b][field0]" required><option value="">Select...</option><option>Glassdoor</option><option>LinkedIn</option></select>`)}
      ${question('Why do you want to work here?', '<textarea name="cards[c][field0]" required></textarea>')}
    </ul><button type="submit">Submit application</button></form>`);

    const result = await filler.fill(data);

    expect(document.querySelector('input[value="Yes"]').checked).toBe(true);
    expect(document.querySelector('select').value).toBe('LinkedIn');
    expect(result.filled).toEqual(expect.arrayContaining([
      'Resume/CV (CV attached)',
      'Are you legally authorized to work in the country for which you are applying?',
      'Please tell us how you heard about this opportunity.',
    ]));
    expect(result.needsYou).toEqual(['Why do you want to work here?']);
    expect(clicks).not.toHaveBeenCalled();
  });

  it('picks a Lever location from its suggestions', async () => {
    page(`<form><label><div class="application-label">Current location</div>
      <div class="application-field">
        <input id="location-input" name="location" type="text" required>
        <input id="selected-location" type="hidden" name="selectedLocation">
        <div class="dropdown-container"><div class="dropdown-results"></div></div>
      </div></label></form>`);
    // Lever lists suggestions as the user types, and keeps only a clicked one.
    const input = document.getElementById('location-input');
    const box = document.querySelector('.dropdown-results');
    input.addEventListener('input', () => setTimeout(() => {
      box.innerHTML = input.value ? '<div>Toronto, ON, CAN</div><div>Toronto, OH, USA</div>' : '';
      [...box.children].forEach((option) => option.addEventListener('click', () => {
        input.value = option.textContent;
        document.getElementById('selected-location').value = option.textContent;
        box.innerHTML = '';
      }));
    }, 100));

    const result = await filler.fill({ ...data, contact: { ...data.contact, location: 'Toronto' } });

    expect(document.getElementById('selected-location').value).toBe('Toronto, ON, CAN');
    expect(result.filled).toContain('Current location');
  });

  it('puts the CV in the labelled resume field, not an autofill box (Ashby)', async () => {
    page(`<form>
      <div class="autofill"><input type="file"><h3>Autofill from resume</h3><p>Upload your resume here to autofill key application fields.</p></div>
      <label for="resume">Resume</label><input id="resume" type="file" required>
    </form>`);
    const result = await filler.fill(data);
    const [autofill, resume] = document.querySelectorAll('input[type="file"]');
    expect(autofill.files).toHaveLength(0);
    expect(resume.files).toHaveLength(1);
    expect(result.filled).toContain('Resume (CV attached)');
  });

  it('selects radios a site draws itself, and reads Workable names', async () => {
    page(`<form>
      <span><strong>*</strong></span><span id="first_label"><strong>First name</strong></span>
      <input id="first" aria-labelledby="first_label" required>
      <span id="cv_label"><strong>Resume</strong></span>
      <label for="cv" id="cv_button" role="button">Choose file</label>
      <input id="cv" type="file" aria-labelledby="cv_label cv_button">
      <span id="q"><strong>Are you eligible to work in the country you are applying?</strong></span>
      <fieldset role="radiogroup" aria-labelledby="q">
        <div role="radio" aria-checked="false" id="yes-option"><label><input type="radio" name="CA_1" value="true" aria-hidden="true"><span>YES</span></label></div>
        <div role="radio" aria-checked="false"><label><input type="radio" name="CA_1" value="false" aria-hidden="true"><span>NO</span></label></div>
      </fieldset>
    </form>`);
    // Workable keeps its own selected state and ignores the hidden input.
    const drawn = document.getElementById('yes-option');
    drawn.addEventListener('click', () => drawn.setAttribute('aria-checked', 'true'));
    document.querySelector('input[value="true"]').addEventListener('click', (event) => event.preventDefault());

    const result = await filler.fill(data);

    expect(drawn.getAttribute('aria-checked')).toBe('true');
    expect(result.filled).toEqual(expect.arrayContaining([
      'First name',
      'Resume (CV attached)',
      'Are you eligible to work in the country you are applying?',
    ]));
  });
});

describe('fill: an upload the site already has', () => {
  // Greenhouse's markup: the profile resume's name sits in the upload's group.
  const upload = (inside) => `
    <form><div role="group" aria-labelledby="up" class="file-upload">
      <div id="up" class="label upload-label">Resume/CV<span class="required">*</span></div>
      <div class="file-upload__wrapper">${inside}
        <p class="file-upload__filetypes">Accepted file types: pdf, doc, docx, txt, rtf</p>
      </div>
      <label class="visually-hidden" for="resume">Attach</label><input id="resume" type="file">
    </div></form>`;

  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('keeps the resume the site already shows', async () => {
    page(upload('<div class="file-upload__filename"><p>Ada Resume 2026.pdf</p><button aria-label="Remove file"></button></div>'));
    const result = await filler.fill(data);
    expect(document.getElementById('resume').files).toHaveLength(0);
    expect(result.filled).toContain('Resume/CV (kept Ada Resume 2026.pdf)');
  });

  it('attaches the CV when the group only lists accepted file types', async () => {
    page(upload(''));
    const result = await filler.fill(data);
    expect(document.getElementById('resume').files[0].name).toBe('Ada CV.pdf');
    expect(result.filled).toContain('Resume/CV (CV attached)');
  });
});

describe('fill: dropdowns', () => {
  it('opens each dropdown and picks the remembered answer, typing to search when needed', async () => {
    const { submitted, clicks } = page(`<form>
      ${dropdown('auth', 'Are you legally authorized to work in the UK?', ['Yes', 'No'])}
      ${dropdown('city', 'Location', ['London, England, United Kingdom', 'Londonderry, Northern Ireland'], { searchable: true })}
      ${dropdown('colour', 'Favourite colour', ['Red', 'Blue'])}
      <button type="submit">Submit</button>
    </form>`);
    wireDropdowns();

    const result = await filler.fill(data);

    expect(document.querySelector('#auth').closest('.select__container').querySelector('.select__single-value').textContent).toBe('Yes');
    expect(document.querySelector('#city').closest('.select__container').querySelector('.select__single-value').textContent)
      .toBe('London, England, United Kingdom');
    expect(result.filled).toEqual(['Are you legally authorized to work in the UK?', 'Location']);
    expect(result.needsYou).toEqual(['Favourite colour']);
    expect(document.getElementById('colour-list').children).toHaveLength(0); // closed again, nothing chosen
    expect(submitted).not.toHaveBeenCalled();
    expect(clicks).not.toHaveBeenCalled();
  });

  it('leaves a dropdown that already has a choice alone', async () => {
    page(`<form>${dropdown('auth', 'Are you legally authorized to work in the UK?', ['Yes', 'No'])}</form>`);
    wireDropdowns();
    document.querySelector('#auth').before(Object.assign(document.createElement('div'), { className: 'select__single-value', textContent: 'No' }));
    const result = await filler.fill(data);
    expect(result.filled).toEqual([]);
    expect(document.getElementById('auth-list').children).toHaveLength(0);
  });

  it('saves a dropdown answer the user picked', async () => {
    page(`<form>${dropdown('colour', 'Favourite colour', ['Red', 'Blue'])}</form>`);
    wireDropdowns();
    await filler.fill(data);
    const input = document.getElementById('colour');
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'ArrowDown', bubbles: true }));
    document.querySelector('#colour-list [role="option"]').click();
    expect(filler.harvest(data)).toEqual([{ question: expect.stringContaining('favourite colour'), answer: 'Red' }]);
  });
});

describe('harvest', () => {
  it('returns only answers the user gave where the filler had none', async () => {
    page(APPLICATION);
    await filler.fill(data);
    document.getElementById('why').value = 'I love the product.';
    document.querySelector('input[name="gender"][value="f"]').checked = true;

    const items = filler.harvest(data);
    expect(items).toEqual([{ question: expect.stringContaining('why do you want to work here'), answer: 'I love the product.' }]);
  });

  it('keeps an answer the user changed after the filler set it', async () => {
    page('<form><label for="n">What is your notice period?</label><input id="n"></form>');
    await filler.fill(data);
    const input = document.getElementById('n');
    input.value = 'Two weeks';
    // A remembered answer exists for this question, so it is not offered again.
    expect(filler.harvest(data)).toEqual([]);
    expect(filler.harvest({ ...data, learned: {} })).toEqual([{ question: 'what is your notice period?', answer: 'Two weeks' }]);
  });
});
