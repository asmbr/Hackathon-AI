// Shared helpers. Everything from the server is shown as TEXT (escaped), never as raw HTML.
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
function esc(s){return String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function fmt(s){return esc(s).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>')}   // only bold, after escaping
async function api(path, body, opts={}){
  const r = await fetch(path, body===undefined ? {credentials:'same-origin'} :
    {method:'POST', credentials:'same-origin', headers:{'Content-Type': opts.type || 'application/json'}, body: opts.raw ? body : JSON.stringify(body)});
  if (opts.blob) return r.ok ? r.blob() : null;
  let j = {}; try { j = await r.json() } catch(e) {}
  j._status = r.status; return j;
}
// brand mark: a seagull over the Tejo, inline SVG (no external assets)
const SEAGULL = '<svg class="mark" width="40" height="40" viewBox="0 0 48 48" aria-hidden="true"><defs><linearGradient id="gvg" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#0f8f81"/><stop offset="1" stop-color="#00edd6"/></linearGradient></defs><path d="M4 25c6-9 12-10 20-2 8-8 14-7 20 2-6-4-12-3-20 6-8-9-14-10-20-6z" fill="url(#gvg)"/><path d="M15 13c3-4 6-4 9-1 3-3 6-3 9 1-3-1.5-6-.8-9 2.6-3-3.4-6-4.1-9-2.6z" fill="currentColor"/><path d="M6 38h36" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><path d="M12 43h24" stroke="#00edd6" stroke-width="2.4" stroke-linecap="round" opacity=".7"/></svg>';
const nowHM = () => new Date().toLocaleTimeString('pt-PT',{hour:'2-digit',minute:'2-digit'});
const eur = n => (Math.round(Number(n)||0)).toLocaleString('en-GB');
// deterministic waveform bars (a picture of a voice note; heights come from the text, not from audio)
function waveBars(seed, n=34){
  let h=2166136261; for(const ch of String(seed||'x')){h^=ch.charCodeAt(0);h=Math.imul(h,16777619)>>>0}
  let out='';for(let i=0;i<n;i++){h^=h<<13;h>>>=0;h^=h>>>17;h^=h<<5;h>>>=0;
    const v=4+((h%100)/100)*18*(0.55+0.45*Math.sin(i/n*Math.PI));out+=`<i style="height:${v.toFixed(1)}px"></i>`}
  return out;
}
const ICONS = {
  orders:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7l9-4 9 4-9 4-9-4z"/><path d="M3 7v10l9 4 9-4V7"/><path d="M12 11v10"/></svg>',
  money:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9z"/><path d="M14 4v5h5"/><path d="M9 13h6M9 17h4"/></svg>',
  credit:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18"/></svg>',
  customer:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6l6 6 4-4 8 8"/><path d="M21 11v5h-5"/></svg>',
  ops:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M1 6h13v10H1z"/><path d="M14 9h4l3 3v4h-7"/><circle cx="5.5" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/></svg>',
  check:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  play:'<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>',
  pause:'<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M6 4h4v16H6zM14 4h4v16h-4z"/></svg>',
};
