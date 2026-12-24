/*
 * ModGent form filler. Injected into an application page (every frame) when
 * the user clicks "Fill this page". It fills what it knows, outlines the
 * required fields it couldn't answer, and stops. It never clicks a button and
 * never submits: the user reviews the form and clicks Submit.
 *
 * The matching rules mirror src/Agent/form_filler.py so the extension and the
 * local agent answer the same questions the same way, and share remembered
 * answers by the same question key. extension/field-cases.json is checked
 * against both.
 */
(function () {
  'use strict';

  // --- Matching rules (pure, ported from form_filler.py) ---

  const collapse = (value) => String(value || '').replace(/\s+/g, ' ').trim();
  const escapeRe = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const hasWord = (text, ...words) => words.some((word) => new RegExp(`\\b${escapeRe(word)}\\b`).test(text));

  const PROTECTED = [
    'race', 'ethnicity', 'ethnic', 'gender', 'sex assigned', 'sexual orientation', 'disability', 'veteran',
    'pronoun', 'demographic', 'self-identif', 'national origin', 'voluntary',
  ];
  const isProtected = (fieldText) => PROTECTED.some((keyword) => fieldText.toLowerCase().includes(keyword));

  const UPLOAD_CV = '__UPLOAD_CV__';

  function matchFieldToValue(fieldText, contact) {
    const text = fieldText.replace(/_/g, ' ').replace(/-/g, ' ');
    if (isProtected(text)) return null;
    if (text.includes('resume') || hasWord(text, 'cv')) return UPLOAD_CV;
    if (text.includes('email')) return contact.email || null;
    // Whole words only: "tell" contains "tel".
    if (hasWord(text, 'phone', 'mobile', 'telephone', 'tel')) return contact.phone || null;
    if (text.includes('linkedin')) return contact.linkedin_url || null;
    if (text.includes('portfolio') || text.includes('website') || text.includes('behance')) return contact.portfolio_url || null;
    const parts = collapse(contact.name).split(' ').filter(Boolean);
    if (text.includes('first name') || text.includes('firstname')) return parts[0] || null;
    if (text.includes('last name') || text.includes('lastname')) return parts.length > 1 ? parts[parts.length - 1] : null;
    if (text.includes('full name') || text.includes('legal name') || text.trim() === 'name') return contact.name || null;
    if (hasWord(text, 'country')) return contact.country || null;
    // Whole words: "relocation" contains "location", "statement" contains "state".
    if (hasWord(text, 'location', 'located', 'city', 'state', 'province', 'region')) return contact.location || null;
    return null;
  }

  // "How did you hear about us?", "Please tell us how you heard about this opportunity."
  const HOW_HEARD = ['how did you hear', 'how did you find', 'how you heard', 'hear about', 'heard about', 'find out about'];

  const YEARS_OF_EXPERIENCE = /\byears?\b.*\bexp|\bexp\w*\b.*\byears?\b|\bhow many years\b/;

  const WORK_AUTHORIZATION = ['work eligib', 'authorized to work', 'authorised to work', 'legally eligible', 'eligible to work', 'entitled to work', 'right to work'];

  function matchRecurring(fieldText, recurring) {
    if (!recurring) return null;
    const pick = (key) => recurring[key] || null;
    if (WORK_AUTHORIZATION.some((phrase) => fieldText.includes(phrase))) return pick('work_authorization');
    if (fieldText.includes('sponsorship') || fieldText.includes('sponsor')) return pick('sponsorship_required');
    if (HOW_HEARD.some((phrase) => fieldText.includes(phrase))) return pick('how_heard');
    if (fieldText.includes('non-compete') || fieldText.includes('noncompete')) return pick('non_compete');
    if (fieldText.includes('relocate') || fieldText.includes('relocation')) return pick('willing_to_relocate');
    if (YEARS_OF_EXPERIENCE.test(fieldText)) return pick('years_experience');
    if (fieldText.includes('salary') || fieldText.includes('compensation')) return pick('salary_expectation');
    return null;
  }

  const questionKey = (text) => collapse(text).toLowerCase().slice(0, 400);

  function findLearned(fieldText, learned) {
    if (!fieldText || isProtected(fieldText) || !learned) return null;
    const key = questionKey(fieldText);
    if (Object.prototype.hasOwnProperty.call(learned, key)) return learned[key];
    for (const [stored, answer] of Object.entries(learned)) {
      if (stored.length < 12 || key.length < 12) continue;
      if (stored.includes(key) || key.includes(stored)) return answer;
    }
    return null;
  }

  /**
   * The saved logistics answers, then contact details, then anything the user
   * taught the agent. Saved answers go first: their phrases are specific, and
   * "authorized to work in the country..." is not asking for the country.
   */
  function desiredValue(fieldText, data) {
    if (isProtected(fieldText)) return null;
    const recurring = matchRecurring(fieldText, data.recurring_answers);
    if (recurring) return recurring;
    const value = matchFieldToValue(fieldText, data.contact || {});
    if (value && value !== UPLOAD_CV) return value;
    return findLearned(fieldText, data.learned);
  }

  /** Joins the clues about a field, dropping repeats and clues already inside a longer one. */
  function mergeIdentifiers(identifiers) {
    const parts = [];
    for (const text of identifiers) {
      const cleaned = collapse(text).toLowerCase();
      if (cleaned && !parts.includes(cleaned)) parts.push(cleaned);
    }
    return parts.filter((part) => !parts.some((other) => part !== other && other.includes(part))).join(' ');
  }

  // --- Reading the page ---

  // The mark sites put on a required field's name: "*", or "✱" on Lever; after it, or before it on Workable.
  const REQUIRED_MARK = /^\s*[*\u2731]\s*|\s*[*\u2731]\s*$/;
  const withoutMark = (text) => text.replace(new RegExp(REQUIRED_MARK.source, 'g'), '');

  const textOf = (node) => collapse(node ? (node.innerText !== undefined ? node.innerText : node.textContent) : '');

  function visible(el) {
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    // Tests run without layout and set this flag; real pages always have client rects for shown elements.
    return el.getClientRects().length > 0 || globalThis.__MODGENT_NO_LAYOUT__ === true;
  }

  function labelFor(el) {
    const id = el.getAttribute('id');
    if (!id) return null;
    return el.ownerDocument.querySelector(`label[for="${CSS.escape(id)}"]`);
  }

  function labelledBy(el) {
    const ids = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    return ids.map((id) => textOf(el.ownerDocument.getElementById(id))).filter(Boolean).join(' ');
  }

  const hasControls = (node) => !!node.querySelector('input, select, textarea, [role="combobox"]');

  /**
   * The question written above a field that has no label of its own, as on
   * Lever: the nearest earlier sibling, a few levels up, that holds text and
   * no other fields.
   */
  function questionAbove(el) {
    for (let node = el.parentElement, depth = 0; node && depth < 6; node = node.parentElement, depth += 1) {
      const before = node.previousElementSibling;
      if (!before) continue;
      if (hasControls(before)) return '';
      const text = textOf(before);
      if (text && text.length <= 300) return text;
    }
    return '';
  }

  /** A label's text; when it wraps a whole widget (an upload with its status), only the part before the field. */
  function labelText(label, el) {
    if (!label) return '';
    const first = label.contains(el) && [...label.children].find((child) => !child.contains(el) && textOf(child));
    return first && label.firstElementChild === first ? textOf(first) : textOf(label);
  }

  /** What a field asks for, from the same clues the local agent reads. */
  function fieldIdentifier(el) {
    const clues = [];
    for (const attr of ['placeholder', 'aria-label', 'name', 'id']) {
      const value = el.getAttribute(attr);
      if (value) clues.push(value);
    }
    const label = labelFor(el) || el.closest('label');
    if (label) clues.push(textOf(label));
    const labelled = labelledBy(el);
    if (labelled) clues.push(labelled);
    if (!label && !labelled && !el.getAttribute('aria-label')) clues.push(questionAbove(el));
    if (el.previousElementSibling) clues.push(textOf(el.previousElementSibling));
    const parentText = textOf(el.parentElement);
    if (parentText && parentText.length <= 240) clues.push(parentText);
    for (const attr of ['data-label', 'data-field', 'data-name']) {
      const value = el.getAttribute(attr);
      if (value) clues.push(value);
    }
    return mergeIdentifiers(clues);
  }

  /** A short, human name for a field, for the popup's lists (matching uses fieldIdentifier). */
  function displayName(el) {
    const label = labelFor(el) || el.closest('label');
    const candidates = [
      labelText(label, el),
      labelledBy(el),
      collapse(el.getAttribute('aria-label') || ''),
      questionAbove(el),
      collapse(el.getAttribute('placeholder') || ''),
    ];
    let name = candidates.find(Boolean) || fieldIdentifier(el);
    // An upload's own label is often just its button ("Attach"); the field's name is in a heading above.
    const BUTTON_WORDS = /\s*\b(choose|select|browse|upload|attach)\b.*$/i;
    if (el.type === 'file' && /^(attach|upload|browse|choose)\b/i.test(name)) {
      const group = el.closest('[role="group"]');
      const named = [labelledBy(el), group && labelledBy(group)].map((text) => (text || '').replace(BUTTON_WORDS, '')).find(Boolean);
      if (named) return withoutMark(named);
      for (let node = el.parentElement, depth = 0; node && depth < 6; node = node.parentElement, depth += 1) {
        const heading = textOf(node.previousElementSibling);
        if (heading && heading.length <= 120) {
          name = heading;
          break;
        }
      }
    }
    // "Resume Choose file": an upload's name can run on into its button's text.
    if (el.type === 'file') name = name.replace(BUTTON_WORDS, '') || name;
    return withoutMark(name);
  }

  function radioQuestion(radio) {
    const legend = radio.closest('fieldset') && radio.closest('fieldset').querySelector('legend');
    const legendText = textOf(legend);
    if (legendText) return legendText;
    const group = radio.closest('[role="radiogroup"]');
    if (group) {
      const text = group.getAttribute('aria-label') || labelledBy(group);
      if (text) return collapse(text);
    }
    return labelledBy(radio) || questionAbove(radio.closest('label') || radio) || fieldIdentifier(radio);
  }

  function optionLabel(input) {
    const label = labelFor(input) || input.closest('label');
    return textOf(label) || textOf(input.parentElement) || collapse(input.value);
  }

  const TEXT_TYPES = new Set(['', 'text', 'email', 'tel', 'url', 'number']);
  const isTextField = (el) =>
    el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && TEXT_TYPES.has((el.getAttribute('type') || '').toLowerCase()));
  // A typed-in dropdown widget (react-select and similar): picking from it needs the user.
  // A text field with a suggestion box beside it (Lever's location) is a dropdown too: the
  // site keeps only a suggestion that was clicked. Not any listbox: a phone field sits beside its country list.
  const SUGGESTIONS = '[class*="dropdown-results"], [class*="suggestions"]';
  const suggestionBox = (el) => (el.parentElement ? el.parentElement.querySelector(SUGGESTIONS) : null);
  const isWidget = (el) => el.getAttribute('role') === 'combobox' || !!el.getAttribute('aria-autocomplete') || !!suggestionBox(el);

  function looksRequired(el) {
    if (el.required || el.getAttribute('aria-required') === 'true') return true;
    const label = labelFor(el) || el.closest('label');
    if (label && REQUIRED_MARK.test(textOf(label))) return true;
    const legend = el.closest('fieldset') && el.closest('fieldset').querySelector('legend');
    return !!legend && REQUIRED_MARK.test(textOf(legend));
  }

  const isPlaceholderOption = (option) => !option || !option.value || /^select(\s+an option|\.{3})?$/i.test(collapse(option.text));

  // --- Writing to the page ---

  /** Sets a value the way typing would, so React and similar frameworks see it. */
  function setValue(el, value) {
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(el, value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function chooseOption(select, desired) {
    const wanted = collapse(desired).toLowerCase();
    if (!wanted) return false;
    const options = [...select.options].filter((option) => collapse(option.text));
    const match =
      options.find((option) => collapse(option.text).toLowerCase() === wanted) ||
      options.find((option) => collapse(option.text).toLowerCase().startsWith(wanted));
    if (!match) return false;
    select.value = match.value;
    select.dispatchEvent(new Event('input', { bubbles: true }));
    select.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  }

  /**
   * Picks a radio the way a click would, so React-style forms see it. Some
   * sites (Workable) draw their own radio and hide the real one; if theirs
   * still isn't selected, it gets the click instead.
   */
  function checkRadio(radio) {
    radio.click();
    if (!radio.checked) {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'checked').set;
      setter.call(radio, true);
      radio.dispatchEvent(new Event('input', { bubbles: true }));
      radio.dispatchEvent(new Event('change', { bubbles: true }));
    }
    const drawn = radio.closest('[role="radio"]');
    if (drawn && drawn.getAttribute('aria-checked') === 'false') drawn.click();
  }

  function attachFile(input, file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // A file the site already holds for this upload, e.g. the resume from the
  // applicant's profile on the job site: its name is shown beside the input.
  // Keep in step with ATTACHED_FILE_JS in src/Agent/form_filler.py.
  const FILE_NAME = /\S\.(?:pdf|docx?|rtf|txt|odt|pages)\b/i;
  function attachedFileName(input) {
    const group = input.closest('[role="group"], fieldset, .file-upload, .field');
    if (!group) return '';
    for (const node of group.querySelectorAll('*')) {
      // Only text-holding leaves, and not the "Accepted file types: pdf, doc" hint.
      if (node.children.length || /filetype|accept/i.test(node.className || '')) continue;
      const text = collapse(node.textContent || '');
      if (text.length <= 120 && FILE_NAME.test(text)) return text;
    }
    return '';
  }

  function cvFile(cv) {
    if (!cv || !cv.base64) return null;
    const bytes = Uint8Array.from(atob(cv.base64), (char) => char.charCodeAt(0));
    return new File([bytes], cv.name || 'CV.pdf', { type: 'application/pdf' });
  }

  const MARK = 'data-modgent';
  const STYLE = { filled: '2px solid #16a34a', 'needs-you': '2px solid #7C3AED' };

  function mark(el, kind, value) {
    el.setAttribute(MARK, kind);
    if (value !== undefined) el.setAttribute(`${MARK}-value`, value);
    el.style.outline = STYLE[kind];
    el.style.outlineOffset = '2px';
  }

  function clearMarks(root) {
    root.querySelectorAll(`[${MARK}]`).forEach((el) => {
      el.removeAttribute(MARK);
      el.removeAttribute(`${MARK}-value`);
      el.style.outline = '';
      el.style.outlineOffset = '';
    });
  }

  function radioGroups(root) {
    const groups = new Map();
    root.querySelectorAll('input[type="radio"]').forEach((radio, index) => {
      if (!visible(radio) && !visible(radio.parentElement || radio)) return;
      const name = radio.name || `radio-${index}`;
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(radio);
    });
    return [...groups.values()];
  }

  // --- Typed-in dropdowns (react-select and similar) ---

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const CHOSEN = '[class*="single-value"], [class*="singleValue"], [class*="multi-value__label"], [class*="multiValue"]';

  /** The visible box around a dropdown's input: what gets outlined, and where its chosen value shows. */
  function widgetShell(el) {
    let node = el.parentElement;
    for (let depth = 0; node && depth < 6; depth += 1, node = node.parentElement) {
      if (node.querySelector(`${CHOSEN}, [class*="placeholder"]`)) return node;
    }
    return el.parentElement || el;
  }

  /** What the dropdown currently shows as chosen, or ''. */
  function widgetValue(el) {
    return textOf(widgetShell(el).querySelector(CHOSEN)) || collapse(el.value);
  }

  function listedOptions(el) {
    const doc = el.ownerDocument;
    const id = el.getAttribute('aria-controls') || el.getAttribute('aria-owns');
    const suggestions = !id && suggestionBox(el);
    if (suggestions) return [...suggestions.children].filter(visible);
    const box = (id && doc.getElementById(id)) || doc;
    return [...box.querySelectorAll('[role="option"], [class*="select__option"]')].filter(visible);
  }

  function matchingOption(options, wanted) {
    const text = (option) => textOf(option).toLowerCase();
    const head = wanted.split(',')[0].trim();
    return (
      options.find((option) => text(option) === wanted) ||
      options.find((option) => text(option).startsWith(wanted)) ||
      (head.length >= 3 ? options.find((option) => text(option).startsWith(head)) : undefined)
    );
  }

  async function waitForMatch(el, wanted, ms) {
    for (let waited = 0; ; waited += 100) {
      const match = matchingOption(listedOptions(el), wanted);
      if (match || waited >= ms) return match;
      await sleep(100);
    }
  }

  /** A key press and release: some dropdowns (Greenhouse's) only react to the release. */
  function pressKey(el, key, keyCode) {
    for (const type of ['keydown', 'keyup']) {
      el.dispatchEvent(new KeyboardEvent(type, { key, code: key, keyCode, which: keyCode, bubbles: true, cancelable: true }));
    }
  }

  /**
   * Opens the dropdown, picks the option matching `desired`, and returns its text.
   * Typing filters searchable ones (such as a location). With no match it closes
   * the list untouched and returns null.
   */
  async function pickFromWidget(el, desired) {
    const wanted = collapse(desired).toLowerCase();
    el.focus();
    pressKey(el, 'ArrowDown', 40);
    let match = await waitForMatch(el, wanted, 800);
    let typed = false;
    if (!match && !el.readOnly) {
      setValue(el, desired);
      pressKey(el, 'End', 35); // a key release tells such dropdowns to show what matches
      typed = true;
      match = await waitForMatch(el, wanted, 3000);
    }
    if (!match) {
      if (typed) setValue(el, '');
      pressKey(el, 'Escape', 27);
      el.blur();
      return null;
    }
    const picked = textOf(match);
    match.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    match.click();
    await sleep(50);
    el.blur();
    return picked;
  }

  /** Runs fn on each item; one odd field must not stop the rest of the form. */
  function eachSafely(items, fn) {
    for (const item of items) {
      try {
        fn(item);
      } catch (error) {
        console.warn('ModGent skipped a field:', error);
      }
    }
  }

  // --- The two actions ---

  /**
   * Fills empty fields from `data` (contact, recurring_answers, learned, cv) and
   * outlines required fields still blank. Returns what it did, for the popup.
   */
  async function fill(data, root = document) {
    clearMarks(root);
    const filled = [];
    const needsYou = [];
    const widgets = [];
    const note = (list, name) => {
      let text = withoutMark(collapse(name));
      if (text.length > 90) text = `${text.slice(0, 89).trimEnd()}…`;
      if (text && !list.includes(text)) list.push(text);
    };
    const file = cvFile(data.cv);

    eachSafely(root.querySelectorAll('input, textarea'), (el) => {
      // aria-hidden inputs are a widget's own bookkeeping (react-select's required check), not a question.
      if (!isTextField(el) || el.disabled || el.getAttribute('aria-hidden') === 'true' || !visible(el)) return;
      // Dropdowns are opened one at a time below, after the plain fields.
      if (isWidget(el)) return void widgets.push(el);
      if (el.readOnly) return;
      const question = fieldIdentifier(el);
      if (collapse(el.value)) return; // Never overwrite what's there.
      const value = question ? desiredValue(question, data) : null;
      if (value) {
        setValue(el, value);
        mark(el, 'filled', value);
        note(filled, displayName(el));
      } else if (looksRequired(el)) {
        mark(el, 'needs-you');
        note(needsYou, displayName(el));
      }
    });

    // Uploads that ask for a resume. Some sites add an unlabelled "autofill from
    // resume" box above the form (Ashby); when a labelled resume field exists,
    // the CV goes only there.
    const cvUploads = [...root.querySelectorAll('input[type="file"]')].filter(
      (el) => !el.disabled && matchFieldToValue(fieldIdentifier(el), data.contact || {}) === UPLOAD_CV,
    );
    const hasOwnLabel = (el) => !!(labelFor(el) || el.closest('label') || labelledBy(el) || el.getAttribute('aria-label'));
    const labelled = cvUploads.filter(hasOwnLabel);
    eachSafely(labelled.length ? labelled : cvUploads, (el) => {
      if (el.files && el.files.length) return;
      const existing = attachedFileName(el);
      // Named before attaching: some sites relabel the upload once it has a file ("Replace file").
      const name = displayName(el);
      if (existing) {
        note(filled, `${name} (kept ${existing})`);
      } else if (file) {
        attachFile(el, file);
        mark(el.closest('label, div') || el, 'filled', file.name);
        note(filled, `${name} (CV attached)`);
      } else {
        note(needsYou, `${name} (no CV uploaded in ModGent)`);
      }
    });

    eachSafely(root.querySelectorAll('select'), (el) => {
      if (el.disabled || !visible(el)) return;
      if (!isPlaceholderOption(el.options[el.selectedIndex])) return;
      const question = fieldIdentifier(el);
      const value = question ? desiredValue(question, data) : null;
      if (value && chooseOption(el, value)) {
        mark(el, 'filled', collapse(el.options[el.selectedIndex].text));
        note(filled, displayName(el));
      } else if (looksRequired(el)) {
        mark(el, 'needs-you');
        note(needsYou, displayName(el));
      }
    });

    eachSafely(radioGroups(root), (radios) => {
      if (radios.some((radio) => radio.checked)) return;
      const question = radioQuestion(radios[0]);
      const value = question ? desiredValue(question.toLowerCase(), data) : null;
      const wanted = collapse(value).toLowerCase();
      const match = wanted && radios.find((radio) => optionLabel(radio).toLowerCase() === wanted);
      if (match) {
        checkRadio(match);
        mark(match.closest('fieldset, [role="radiogroup"]') || match, 'filled', optionLabel(match));
        note(filled, question);
      } else if (radios.some(looksRequired)) {
        mark(radios[0].closest('fieldset, [role="radiogroup"]') || radios[0], 'needs-you');
        note(needsYou, question);
      }
    });

    for (const el of widgets) {
      try {
        if (widgetValue(el)) continue; // Never change a choice already made.
        const question = fieldIdentifier(el);
        const value = question ? desiredValue(question, data) : null;
        const picked = value ? await pickFromWidget(el, value) : null;
        if (picked) {
          mark(widgetShell(el), 'filled', picked);
          note(filled, displayName(el));
        } else if (looksRequired(el)) {
          mark(widgetShell(el), 'needs-you');
          note(needsYou, displayName(el));
        }
      } catch (error) {
        console.warn('ModGent skipped a field:', error);
      }
    }

    return { filled, needsYou, frame: location.hostname };
  }

  /**
   * Answers the user typed or chose where the filler had none. These become
   * remembered answers, keyed like the local agent's. Protected questions,
   * values the filler set, and contact details are left out.
   */
  function harvest(data, root = document) {
    const items = [];
    const add = (question, answer) => {
      const q = collapse(question);
      const a = collapse(answer);
      if (!q || !a || q.length < 3 || isProtected(q.toLowerCase())) return;
      if (desiredValue(q.toLowerCase(), data)) return;
      if (matchFieldToValue(q.toLowerCase(), data.contact || {})) return;
      if (!items.some((item) => questionKey(item.question) === questionKey(q))) items.push({ question: q, answer: a });
    };
    const setByUs = (el, value) => el.getAttribute(`${MARK}-value`) === value;

    root.querySelectorAll('input, textarea').forEach((el) => {
      if (!isTextField(el) || !visible(el)) return;
      if (isWidget(el)) {
        const chosen = widgetValue(el);
        if (chosen && !setByUs(widgetShell(el), chosen)) add(fieldIdentifier(el), chosen);
        return;
      }
      const value = collapse(el.value);
      if (value && !setByUs(el, value)) add(fieldIdentifier(el), value);
    });
    root.querySelectorAll('select').forEach((el) => {
      if (!visible(el) || isPlaceholderOption(el.options[el.selectedIndex])) return;
      const value = collapse(el.options[el.selectedIndex].text);
      if (!setByUs(el, value)) add(fieldIdentifier(el), value);
    });
    radioGroups(root).forEach((radios) => {
      const checked = radios.find((radio) => radio.checked);
      if (!checked) return;
      const holder = checked.closest('fieldset, [role="radiogroup"]') || checked;
      const value = optionLabel(checked);
      if (!setByUs(holder, value)) add(radioQuestion(radios[0]), value);
    });
    return items;
  }

  globalThis.ModGentFiller = {
    fill,
    harvest,
    rules: { isProtected, matchFieldToValue, matchRecurring, findLearned, desiredValue, questionKey, mergeIdentifiers, UPLOAD_CV },
  };
})();
