// A small syntax highlighter: enough to read a diff, no outside library.

const KEYWORDS = {
  py: "and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield match case self",
  js: "as async await break case catch class const continue debugger default delete do else export extends false finally for from function if import in instanceof interface let new null of return static super switch this throw true try type typeof undefined var void while with yield enum implements private protected public readonly",
  sh: "if then else elif fi for in do done case esac while until function return export local set unset echo exit",
  css: "",
  json: "true false null",
  html: "",
  md: "",
};

const LANG = { py: "py", js: "js", mjs: "js", cjs: "js", ts: "js", tsx: "js", jsx: "js", go: "js", java: "js", kt: "js", rs: "js", c: "js", h: "js", cpp: "js", cs: "js", swift: "js", rb: "py", sh: "sh", zsh: "sh", bash: "sh", json: "json", css: "css", scss: "css", html: "html", htm: "html", xml: "html", vue: "html", svelte: "html", md: "md", yaml: "sh", yml: "sh", toml: "sh" };

export function language(path) {
  const ext = (path.split(".").pop() || "").toLowerCase();
  return LANG[ext] || "plain";
}

const COMMENT = { py: /#.*$/, sh: /#.*$/, js: /\/\/.*$/, css: /\/\*.*?(\*\/|$)/, html: /<!--.*?(-->|$)/, json: null, md: null, plain: null };
const STRING = /("(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?|`(?:[^`\\]|\\.)*`?)/;
const NUMBER = /\b(\d[\d_]*\.?\d*(?:e[+-]?\d+)?|0x[\da-f]+)\b/i;
const WORD = /[A-Za-z_$][\w$]*/;

// The earliest of a string, number, word, comment or decorator in the rest of a line.
function nextToken(rest, lang) {
  const candidates = [
    ["str", rest.match(STRING)],
    ["num", rest.match(NUMBER)],
    ["word", rest.match(WORD)],
    ["com", COMMENT[lang] ? rest.match(COMMENT[lang]) : null],
    ["dec", lang === "py" ? rest.match(/@[\w.]+/) : null],
  ].filter(([, m]) => m);
  candidates.sort((a, b) => a[1].index - b[1].index);
  return candidates[0] || null;
}

function wordKind(value, rest, words) {
  if (words.has(value)) return "kw";
  if (/^\s*\(/.test(rest)) return "fn";
  return /^[A-Z][A-Za-z0-9]*$/.test(value) && value.length > 1 ? "type" : "";
}

function tokens(text, lang) {
  if (lang === "md") return markdown(text);
  if (lang === "html") return markup(text);
  const words = new Set((KEYWORDS[lang] || "").split(" "));
  const out = [];
  let rest = text;
  while (rest) {
    const found = nextToken(rest, lang);
    if (!found) { out.push(["", rest]); break; }
    const [kind, match] = found;
    if (match.index) out.push(["", rest.slice(0, match.index)]);
    const value = match[0];
    rest = rest.slice(match.index + value.length);
    out.push([kind === "word" ? wordKind(value, rest, words) : kind, value]);
  }
  return lang === "json" ? jsonKeys(out) : out;
}

function jsonKeys(parts) {
  return parts.map(([kind, value], i) => {
    const next = parts.slice(i + 1).find(([, v]) => v.trim());
    return kind === "str" && next && next[1].trim().startsWith(":") ? ["key", value] : [kind, value];
  });
}

// Split a line by a global pattern: plain text between matches, and the parts partsOf gives each match.
function scan(text, pattern, partsOf) {
  const out = [];
  let last = 0;
  let match;
  while ((match = pattern.exec(text))) {
    if (match.index > last) out.push(["", text.slice(last, match.index)]);
    out.push(...partsOf(match));
    last = pattern.lastIndex;
  }
  if (last < text.length) out.push(["", text.slice(last)]);
  return out;
}

function markupParts(match) {
  if (match[1]) return [["com", match[1]]];
  if (match[2]) return [["kw", match[2]]];
  if (match[3]) return [["fn", match[3]], ["", match[4]]];
  return match[5] ? [["str", match[5]]] : [["kw", match[6]]];
}

function markup(text) {
  return scan(text, /(<!--.*?(?:-->|$))|(<\/?[\w-]+)|([\w-:@]+)(=)|("[^"]*"?|'[^']*'?)|(\/?>)/g, markupParts);
}

function markdown(text) {
  if (/^\s*#{1,6}\s/.test(text)) return [["kw", text]];
  if (/^\s*```/.test(text)) return [["com", text]];
  return scan(text, /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)]+\))/g, (match) => [[match[1] ? "str" : match[2] ? "kw" : "fn", match[0]]]);
}

export function highlight(text, lang) {
  const holder = document.createDocumentFragment();
  if (lang === "plain") { holder.append(text); return holder; }
  tokens(text, lang).forEach(([kind, value]) => {
    if (!kind) { holder.append(value); return; }
    const span = document.createElement("span");
    span.className = "t-" + kind;
    span.textContent = value;
    holder.append(span);
  });
  return holder;
}
