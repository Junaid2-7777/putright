// Just enough of a browser to run the script of one page over given replies: node tests/browser.js < {html, scripts, replies, search, then}
// Prints what a person can see on the page as {id: text}, and the value of `then`, which runs in the page.
const vm = require('node:vm')
const VOID = /^(meta|link|input|br|img|progress)$/
class El {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.childNodes = []; this.dataset = {}; this.style = {setProperty(k, v) { this[k] = v }}; this.attributes = {}; this.className = ''; this.hidden = false; this.value = ''; this.classList = {toggle() {}, add: c => { if (!this.is(c)) this.className = `${this.className} ${c}`.trim() }, remove: c => { this.className = this.className.split(' ').filter(x => x !== c).join(' ') }, contains: c => this.is(c)} }
  is(c) { return this.className.split(' ').includes(c) }
  add(at, nodes) { for (const n of nodes) { if (n instanceof El) { n.remove(); n.parent = this } this.childNodes.splice(at++, 0, n instanceof El ? n : String(n)) } }
  append(...nodes) { this.add(this.childNodes.length, nodes) }
  prepend(...nodes) { this.add(0, nodes) }
  before(...nodes) { this.parent.add(this.parent.childNodes.indexOf(this), nodes) }
  after(...nodes) { this.parent.add(this.parent.childNodes.indexOf(this) + 1, nodes) }
  insertBefore(node, other) { node.remove(); this.add(other ? this.childNodes.indexOf(other) : this.childNodes.length, [node]) }
  replaceChildren(...nodes) { for (const c of this.children) c.parent = null; this.childNodes = []; this.append(...nodes) }
  replaceWith(...nodes) { this.before(...nodes); this.remove() }
  remove() { if (this.parent) this.parent.childNodes.splice(this.parent.childNodes.indexOf(this), 1); this.parent = null }
  setAttribute(k, v) { this.attributes[k] = String(v); if (k === 'class') this.className = v; if (k === 'hidden') this.hidden = true; if (k === 'id') this.id = v }
  removeAttribute(k) { delete this.attributes[k] }
  getAttribute(k) { return this.attributes[k] ?? null }
  get children() { return this.childNodes.filter(n => n instanceof El) }
  get parentNode() { return this.parent }
  get isConnected() { return true }
  get firstElementChild() { return this.children[0] }
  get lastElementChild() { return this.children.at(-1) }
  get firstChild() { const n = this.childNodes[0]; return typeof n === 'string' ? new Words(this, 0) : n }
  get lastChild() { const n = this.childNodes.at(-1); return typeof n === 'string' ? new Words(this, this.childNodes.length - 1) : n }
  get textContent() { return this.childNodes.map(n => typeof n === 'string' ? n : n.textContent).join('') }
  set textContent(text) { this.childNodes = text === '' ? [] : [String(text)] }
  all() { return this.children.flatMap(c => [c, ...c.all()]) }
  querySelectorAll(what) { return this.all().filter(n => what.split(',').some(w => w[0] === '.' ? n.className.split(' ').includes(w.slice(1)) : n.tagName === w.toUpperCase())) }
  querySelector(what) { return this.querySelectorAll(what)[0] || null }
  contains() { return false }
  addEventListener() {}
  scrollIntoView() {}
  scrollTo() {}
  focus() {}
  getBoundingClientRect() { return {top: 0, bottom: 10} }
  // What can be read: nothing hidden, and of a closed <details> only its first line
  seen() { return this.hidden ? '' : this.childNodes.map((n, i) => typeof n === 'string' ? n : this.tagName === 'DETAILS' && !this.open && i ? '' : n.seen()).filter(t => t.trim()).join(this.childNodes.some(n => typeof n === 'string' && n.trim()) ? '' : '\n') }
}
class Words { constructor(box, at) { this.box = box; this.at = at } set textContent(t) { this.box.childNodes[this.at] = t } get textContent() { return this.box.childNodes[this.at] } }
function parse(html) {
  const root = new El('html'); let here = root
  for (const [, end, tag, attributes, text] of html.matchAll(/<(\/?)([a-z][\w]*)([^>]*)>|([^<]+)/gi)) {
    if (text !== undefined) { if (text.trim()) here.append(text.replace(/&nbsp;/g, ' ')) }
    else if (end) here = here.parent || root
    else { const n = new El(tag); for (const [, k, v] of attributes.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) n.setAttribute(k, v ?? ''); here.append(n); if (!VOID.test(tag)) here = n }
  }
  return root
}
const given = JSON.parse(require('node:fs').readFileSync(0, 'utf8')), root = parse(given.html.replace(/<!doctype[^>]*>|<script[\s\S]*?<\/script>/gi, '')), sent = [], kept = {}
const byId = id => root.all().find(n => n.id === id)
const page = vm.createContext({
  localStorage: {getItem: k => kept[k] ?? null, setItem: (k, v) => { kept[k] = String(v) }},
  console, URLSearchParams, window: {}, innerWidth: 1280, innerHeight: 800, heard: {}, addEventListener(what, tell) { page.heard[what] = tell }, location: {search: given.search || '', hash: given.hash || '', pathname: given.path || '/'}, navigator: {}, history: {pushState() {}, replaceState() {}}, setTimeout() {}, clearTimeout() {}, setInterval() {}, clearInterval() {}, performance: {now: () => 0}, requestAnimationFrame() {}, scrollTo() {}, matchMedia: () => ({matches: false}), CSS: {escape: x => x},
  document: Object.assign(root, {getElementById: byId, createElement: tag => new El(tag), body: root.all().find(n => n.tagName === 'BODY'), activeElement: {matches: () => false, dataset: {}}}),
  fetch: async (url, options) => { if (options) sent.push([url, options.body]); return {ok: url in given.replies || !!options, json: async () => structuredClone(given.replies[url] ?? {})} },
})
const settled = async () => { for (let i = 0; i < 50; i++) await new Promise(setImmediate) }
;(async () => {
  for (const script of given.scripts) vm.runInContext(script, page)
  await settled()
  const value = given.then ? await vm.runInContext(`(async () => (${given.then}))()`, page) : null
  await settled()
  console.log(JSON.stringify({value: value ?? null, sent, text: Object.fromEntries(root.all().filter(n => n.id).map(n => [n.id, n.seen()]))}))
})()
