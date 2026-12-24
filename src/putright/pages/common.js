// Everything from people, models and GitHub is placed as text, never as HTML.
const $ = id => document.getElementById(id)
function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text !== undefined) node.textContent = text
  return node
}
async function call(url, options) {
  const reply = await fetch(url, options).catch(() => { throw new Error('The connection was lost. Please try again.') })
  const body = await reply.json().catch(() => ({}))
  if (!reply.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'That did not work. Please check what you typed and try again.')
  return body
}
const get = url => call(url)
const send = (url, body) => call(url, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body || {})})
async function loop(work, every) {
  try { await work(); document.body.classList.remove('offline') } catch (error) { console.error(error); document.body.classList.add('offline') }
  setTimeout(() => loop(work, every), every)
}
const day = date => new Date(date.length === 10 ? date + 'T12:00' : date).toLocaleDateString('en-GB', {day: 'numeric', month: 'long', year: 'numeric'})
// A version of a page is its date: 2025.1.21
const dated = version => { const [y, m, d, at] = version.split('.'); return day([y, m, d].map(x => (x ?? '').padStart(2, '0')).join('-')) + (at ? `, ${at.slice(0, 2)}:${at.slice(2)} UTC` : '') }  // at: the time, if it is not the first version of its day
const count = (n, one, many = one + 's') => `${n.toLocaleString('en')} ${n === 1 ? one : many}`
const doing = {search: 'Searching the release', list: 'Reading what a module offers', read: 'Reading the source', add: 'Adding a separate package', proof: 'Checking the answer', 'look up': 'Looking up where the import went'}

function inline(node, text) {
  text.split(/(`[^`]+`)/).forEach(part => node.append(part.startsWith('`') && part.length > 2 ? el('code', '', part.slice(1, -1)) : part))
  return node
}
const FENCE = /```(?:python|py)?[^\n]*\n([\s\S]*?)```/g
const codeOf = text => [...text.matchAll(FENCE)].map(m => m[1].trimEnd()).join('\n\n') || text

// Lines that are not in the other version are marked.
function codeBox(code, other, cls) {
  const box = el('div', 'code'), pre = el('pre'), inner = el('code'), copy = el('button', 'copy', 'Copy')
  const same = other === undefined ? null : new Set(other.split('\n').map(l => l.trim()))
  for (const line of code.split('\n')) inner.append(el('span', same && line.trim() && !same.has(line.trim()) ? cls : '', line))
  copy.type = 'button'
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(code); copy.textContent = 'Copied' } catch { getSelection().selectAllChildren(inner); copy.textContent = 'Press Ctrl+C' }
    setTimeout(() => copy.textContent = 'Copy', 1800)
  }
  pre.tabIndex = 0; pre.setAttribute('aria-label', 'Code'); pre.append(inner); box.append(pre, copy)
  return box
}
function prose(text, other, cls) {
  const box = el('div', 'prose')
  text.split(new RegExp(FENCE.source)).forEach((part, i) => {
    if (i % 2) return box.append(codeBox(part.trimEnd(), other, cls))
    for (const block of part.split(/\n{2,}/)) {
      const lines = block.split('\n').filter(l => l.trim()), bullet = /^\s*[-*] /
      if (lines.length && lines.every(l => l.startsWith('>'))) {
        const page = el('blockquote'); lines.map(l => l.slice(1).trim()).filter(Boolean).forEach(l => page.append(el('p', '', l))); box.append(page); continue
      }
      const words = lines.filter(l => !bullet.test(l)), items = lines.filter(l => bullet.test(l))
      if (words.length) box.append(inline(el('p'), words.join(' ')))
      if (items.length) { const list = el('ul'); items.forEach(l => list.append(inline(el('li'), l.replace(bullet, '')))); box.append(list) }
    }
  })
  return box
}

// What changes between two versions of the code: the names each one takes from the library, or else the calls it makes on them.
function swap(before, after, family) {
  const read = code => {
    const from = new Map(), calls = new Set()
    const rest = code.replace(/^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]*\)|[^\n]+)/gm, (_, module, names) => {
      if (module.startsWith(family)) for (const part of names.replace(/[()\\]|#.*/g, '').split(',')) if (part.trim()) from.set(part.trim().split(/\s/)[0], module)
      return ''
    })
    for (const [found, name] of rest.matchAll(/\b([A-Za-z_]\w*)(?:\.\w+)?(?=\()/g)) if (from.has(name)) calls.add(found + '()')
    return {from, calls}
  }
  const a = read(before), b = read(after), only = (x, y) => [...x].filter(n => !y.has(n))
  let out = only(a.from.keys(), b.from), put = only(b.from.keys(), a.from)
  for (const [name, module] of a.from) if (b.from.has(name) && b.from.get(name) !== module) { out.push(module); put.push(b.from.get(name)) }
  if (!out.length && !put.length) { out = only(a.calls, b.calls); put = only(b.calls, a.calls) }
  return {out: [...new Set(out)], put: [...new Set(put)]}
}
function names(list, cls, most = 6) {
  const box = el('span', 'names')
  for (const name of list.slice(0, most)) box.append(el('span', cls, name))
  if (list.length > most) box.append(el('span', 'note', `and ${list.length - most} more`))
  return box
}
function fact(list, label, ...values) {
  const value = el('dd'); value.append(...values); list.append(el('dt', '', label), value)
}
// Only the sentences on where to look and whom to ask get links. This program wrote them, below everything else. Old answers and lines of a page are other people's text.
const CLOSING = /^(?:A program compared every |Only this part of the answer was checked: |A person approved this message\.|A person wrote this answer|Before a person changed the wording of this message, )/
function linked(box) {
  const all = [...box.children], own = 'You can look for yourself: ', end = all.findLastIndex(p => p.tagName === 'P' && CLOSING.test(p.textContent))
  for (const p of [all.find((p, i) => p.textContent.startsWith(own) && (i === end - 1 || i === all.length - 1)), end > 0 && end === all.length - 2 ? all[end + 1] : null]) {
    if (p?.tagName !== 'P') continue
    const parts = p.textContent.split(/(https?:\/\/[^\s<>]*[^\s<>.,;:!?)])/)
    p.replaceChildren(...parts.map((part, i) => { if (i % 2 === 0) return part; const a = el('a', '', part); a.href = part; a.rel = 'noreferrer'; a.target = '_blank'; return a }))
  }
  return box
}
// The correction as the person receives it. The desk shows the same thing before it is sent. Yellow paper goes to a person, white stays here.
function slip(message, before, family, note, label = 'Correction', stays = false) {
  const box = el('section', stays ? 'slip stays' : 'slip'), text = linked(prose(message, before, 'fresh')), head = el('p', 'slip-top')
  head.append(el('b', '', label), el('span', '', note)); box.append(head, text)
  const told = said(message), lead = message.includes('\n\nThe page, as it stood on ') && told.answer && !told.answer.startsWith('>') ? [...text.children].find(p => p.tagName === 'P' && told.answer.startsWith(p.textContent)) : null
  if (lead) {  // the right answer comes in print, its new figures in blue
    const now = told.opens ? written(lead.textContent, said(before).answer) : all(lead.textContent)
    now.className = 'print lead'; lead.replaceWith(now)
  }
  // What the page said before is there for whoever wants to look. The new lines stay in sight.
  const then = [...text.children].find(p => p.tagName === 'P' && /^(The page of .* said|Before that, it said):$/.test(p.textContent)), lines = then?.nextElementSibling
  if (lines?.tagName === 'BLOCKQUOTE') { const old = el('details'); old.append(el('summary', '', then.textContent.replace(/^Before that, it said:$/, 'What the page said before').replace(/:$/, ''))); then.replaceWith(old); old.append(lines) }
  const {out, put} = swap(before, codeOf(message), family), list = el('dl', 'swap')
  // Code can also stop using a name that still works. If the message names what broke, only that is struck.
  const words = message.split('```')[0], named = out.filter(n => words.includes(n.replace('()', '')))
  if (out.length) fact(list, 'Take out', names(named.length ? named : out, 'struck'))
  if (put.length) fact(list, 'Put in', names(put, 'put'))
  if (list.children.length) head.after(list)
  tested(text, [...text.children].find(p => /^I (ran|checked) /.test(p.textContent)))
  return box
}
// How the code was tested is said right above the code.
function tested(text, line) {
  if (!line) return
  line.className = 'tested'
  const code = text.querySelector('.code')
  code ? code.before(line) : text.append(line)
}

// Arrow keys move inside a group of squares or rows. A group with one stop takes a single press of Tab.
function roam(box, item, oneStop, then) {
  box.addEventListener('keydown', e => {
    const all = [...box.querySelectorAll(item)].filter(n => n.offsetParent), at = all.indexOf(document.activeElement)
    const wide = all.findIndex(n => n.offsetTop > all[0].offsetTop), row = wide < 0 ? all.length : wide
    const to = all[at + ({ArrowRight: 1, ArrowLeft: -1, ArrowDown: row, ArrowUp: -row}[e.key] || NaN)]
    if (at < 0 || !to) return
    e.preventDefault(); e.stopPropagation(); to.focus(); then?.(to)
  })
  if (oneStop) box.addEventListener('focusin', e => { box.querySelectorAll('[tabindex="0"]').forEach(n => n.tabIndex = -1); e.target.tabIndex = 0 })
}

/* An editor's marks on an answer. No model draws them: they compare the figures of two texts. */
const MONTHS = '(?:January|February|March|April|May|June|July|August|September|October|November|December)'
// 40 images per hour, 5 GB, 6-hour, March 1, 2025, unlimited. Not the digits of IPv4 or /64
const FIGURE = new RegExp(`${MONTHS} \\d{1,2}(?:, \\d{4})?|\\d{1,2} ${MONTHS}(?: \\d{4})?|(?<![\\w./])[$€£]?\\d[\\d,.]*(?:-(?:second|minute|hour|day|week|month|year)\\b)?(?:\\s?(?:million|[KMGT]i?B|%|[KM]\\b))?(?:(?: [A-Za-z][\\w-]*){0,6}? (?:per|an?|every) (?:\\d+ )?(?:second|minute|hour|day|week|month|year|user|seat)s?\\b)?|\\bunlimited\\b`, 'gi')
const figures = text => [...text.matchAll(FIGURE)].map(m => {
  const words = m[0].replace(/[.,]+$/, ''), rate = words.match(/ (?:per|an?|every) ((?:\d+ )?[a-z]+?)s?$/i)?.[1].toLowerCase() || ''
  const size = words.match(/^[$€£]?([\d.,]*\d)\s?(million|K\b|M\b)?/i)
  const number = new RegExp(MONTHS, 'i').test(words) || !size ? words.toLowerCase() : String(+size[1].replace(/,/g, '') * ({million: 1e6, m: 1e6, k: 1e3}[size[2]?.toLowerCase()] || 1))
  return {at: m.index, words, number, rate}
})
const all = (text, tag, cls) => { if (text.includes('```')) return prose(text); const box = el('p', text.length > 420 ? 'print long' : 'print'); box.append(tag ? el(tag, cls || '', text) : text); return box }
function marks(text, hit, tag) {
  if (text.includes('```')) return prose(text)
  const box = el('p', text.length > 420 ? 'print long' : 'print'); let at = 0
  for (const f of figures(text)) if (hit(f)) { box.append(text.slice(at, f.at), el(tag, '', f.words)); at = f.at + f.words.length }
  box.append(text.slice(at)); return box
}
/* before: what was said. after: the new answer. lines: what the page says now. A figure is struck if neither has it any more, or if the new answer gives it at another rate. */
function struck(before, after, lines) {
  const said = figures(after), there = new Set([...said, ...figures(lines)].map(f => f.number))
  return marks(before, f => !there.has(f.number) || (f.rate && said.some(s => s.number === f.number && s.rate) && !said.some(s => s.number === f.number && s.rate === f.rate)), 'del')
}
const written = (after, before) => { const old = figures(before); return marks(after, f => !old.some(o => o.number === f.number && (!f.rate || !o.rate || o.rate === f.rate)), 'ins') }
/* The answer inside a message of this program, without the greeting, the note on what changed and the proof. The same rules as in edited.py */
const GREETING = /^(?:Hi|Hello|Hey|Dear|Good (?:morning|afternoon|evening))(?: [A-Z][\w'’-]*){0,3}[.,!]\s*/gm, OPENS = /^On \d{1,2} \w+ \d{4} (?:I|we) (?:gave|told|answered) you\b/
function said(message) {
  const parts = message.replace(GREETING, '').split('\n\n'), proof = parts.findIndex(p => p.startsWith('The page, as it stood on ')), head = proof < 0 ? parts : parts.slice(0, proof)
  const note = head.find(p => /^What (changed|was wrong|differs|is different): /.test(p))
  const opens = head.find(p => OPENS.test(p))
  return {opens: opens || '', answer: head.filter(p => p !== note && p !== opens).join('\n\n'), note: note?.replace(/^What [\w ]+: /, '') || ''}
}
