// Shared helpers. Everything from the server is shown as TEXT (escaped), never as raw HTML.
const $ = s => document.querySelector(s);
function esc(s){return String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function fmt(s){return esc(s).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>')}   // only bold, after escaping
async function api(path, body, opts={}){
  const r = await fetch(path, body===undefined ? {credentials:'same-origin'} :
    {method:'POST', credentials:'same-origin', headers:{'Content-Type': opts.type || 'application/json'}, body: opts.raw ? body : JSON.stringify(body)});
  if (opts.blob) return r.ok ? r.blob() : null;
  let j = {}; try { j = await r.json() } catch(e) {}
  j._status = r.status; return j;
}
const SEAGULL = '<svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="16" fill="#f6f1e7"/><path d="M5 17c4-5 7-5 11 0 4-5 7-5 11 0" stroke="#14324f" stroke-width="2.4" fill="none" stroke-linecap="round"/></svg>';
