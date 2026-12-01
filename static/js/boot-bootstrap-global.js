/* Makes bootstrap global for the module scripts. Was inline in index.html; a file so the page can say script-src 'self'. */
// Ensure bootstrap is globally available for module scripts
// (absent when the server did not send it: utils/vendor-check.js says so)
if (typeof bootstrap !== 'undefined') window.bootstrap = bootstrap;
