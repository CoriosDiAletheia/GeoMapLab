/* Idioma de la página. El servidor antepone I18N = { idioma, dic, version }. Los textos del código están en español; el diccionario los traduce. */
const IDIOMA = I18N.idioma, LOC = IDIOMA === 'es' ? 'es-MX' : 'en-US';
function i18n(texto, ...valores) {
  const s = String(texto), k = s.trim(), v = k ? I18N.dic[k] : undefined;
  const r = typeof v === 'string' ? s.replace(k, () => v) : s;
  return valores.length ? r.replace(/\{(\d+)\}|\{\{|\}\}/g, (m, n) => n === undefined ? m[0] : String(valores[+n])) : r;
}
/* Nombre visible de un tipo de infraestructura: en la base están en español. */
const tipoInfra = (cat, t) => I18N.dic[cat + '|' + t] || i18n(t || '');
if (typeof document !== 'undefined') {
  document.documentElement.lang = IDIOMA;
  if (IDIOMA !== 'es') {
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n; (n = w.nextNode());) if (n.nodeValue.trim() && !['SCRIPT', 'STYLE'].includes(n.parentNode.nodeName)) n.nodeValue = i18n(n.nodeValue);
    for (const e of document.querySelectorAll('[title],[placeholder],[aria-label]')) for (const a of ['title', 'placeholder', 'aria-label']) if (e.hasAttribute(a)) e.setAttribute(a, i18n(e.getAttribute(a)));
  }
}
