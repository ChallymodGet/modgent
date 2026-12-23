// Applies the saved dark theme before first paint. A file (not an inline
// script) so the Content-Security-Policy in vercel.json needs no hash for it.
try {
  if (localStorage.getItem('jobagent-theme') === 'dark') {
    document.documentElement.classList.add('dark');
    document.querySelector('meta[name="theme-color"]').setAttribute('content', '#0a0a0f');
  }
} catch (e) {}
