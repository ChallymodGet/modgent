// Shows the privacy contact from the server's PRIVACY_CONTACT setting (an
// email address or a web link). The section stays hidden until it is set.
// A separate file, not an inline script, so the Content-Security-Policy in
// vercel.json allows it without a hash.
fetch('/config')
  .then((response) => (response.ok ? response.json() : {}))
  .then(({ privacy_contact: contact }) => {
    if (!contact) return;
    const link = document.getElementById('contact-link');
    const isEmail = contact.includes('@') && !contact.includes('://');
    if (!isEmail && !contact.startsWith('https://')) return;
    link.href = isEmail ? `mailto:${contact}` : contact;
    link.textContent = contact;
    document.getElementById('contact').hidden = false;
  })
  .catch(() => {});
