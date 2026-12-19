import zh from '../i18n/zh.js';
import en from '../i18n/en.js';

const dicts = { zh, en };
let current = 'zh';

export const lang = () => current;
export function setLang(l) { current = dicts[l] ? l : 'en'; document.documentElement.lang = current === 'zh' ? 'zh-CN' : 'en'; }
export function guessLang() { return (navigator.language || 'en').toLowerCase().startsWith('zh') ? 'zh' : 'en'; }

function fill(text, params) {
  return text.replace(/\{(\w+)\}/g, (m, k) => {
    if (!params || !(k in params)) return m;
    const v = params[k];
    return typeof v === 'object' ? JSON.stringify(v) : String(v);
  });
}

// t('key', {param}) -> text in the current language, English if missing, the key itself as the last resort
export function t(key, params) {
  const s = dicts[current][key] ?? dicts.en[key] ?? key;
  return fill(s, params);
}

// error or check result {code, params, text} from the Python side
export function errText(e) {
  if (!e) return '';
  const own = dicts[current].err && dicts[current].err[e.code];
  return own ? fill(own, e.params) : (e.text || e.code);
}
