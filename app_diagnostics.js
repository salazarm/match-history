/* Local diagnostics only. Never include match payloads or credentials. */
(() => {
  'use strict';
  const session = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  const recent = new Map();
  function report(error, details = {}) {
    const message = String(error?.message || error || 'Unknown error').slice(0, 2000);
    const key = details.phase + ':' + message + ':' + details.asset;
    const now = Date.now();
    if (now - (recent.get(key) || 0) < 5000) return;
    if (recent.size > 200) recent.clear();
    recent.set(key, now);
    const event = {session, kind: details.phase || 'javascript', page: location.pathname,
      view: document.querySelector('[role="tab"][aria-selected="true"]')?.textContent?.trim() || (location.pathname.startsWith('/matches/')?'opening-match':'history'),
      message, stack: String(error?.stack || '').slice(0, 8000),
      asset: String(details.asset || '').slice(0, 500), line: details.line || 0, column: details.column || 0};
    fetch('/api/diagnostics', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(event),keepalive:true}).catch(() => {});
  }
  window.AppDiagnostics = {report};
  window.addEventListener('error', event => {
    const resource = event.target && event.target !== window;
    report(event.error || event.message || 'Resource failed to load', {phase:resource?'resource-load':'javascript',
      asset:resource ? event.target.getAttribute?.('src') || event.target.getAttribute?.('href') : event.filename,
      line:event.lineno,column:event.colno});
  }, true);
  window.addEventListener('unhandledrejection', event => report(event.reason, {phase:'unhandled-rejection'}));
})();
