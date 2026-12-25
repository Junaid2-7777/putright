// A real browser on the plain files of the site: node tests/chrome.js < {chrome, site, path, width, height, then, shots}
// The folder is served as a web host would, with the headers of its vercel.json, and with those of `headers` in their place. `then` is the inside of an async function that runs in the page. `shots`: {name in then: file}, each taken by `await shot(name)`.
// Prints {value, errors: what the page or its worker complained about, outside: addresses that are not of this site}. It needs no package: Chrome is asked over the socket that Node has built in.
const fs = require('node:fs'), http = require('node:http'), os = require('node:os'), path = require('node:path'), {spawn} = require('node:child_process')
const given = JSON.parse(fs.readFileSync(0, 'utf8')), KINDS = {html: 'text/html', js: 'text/javascript', mjs: 'text/javascript', css: 'text/css', json: 'application/json', svg: 'image/svg+xml', wasm: 'application/wasm', woff2: 'font/woff2', txt: 'text/plain', png: 'image/png', zip: 'application/zip'}
const headers = Object.fromEntries(JSON.parse(fs.readFileSync(path.join(given.site, 'vercel.json'), 'utf8')).headers[0].headers.map(h => [h.key, h.value]).concat(Object.entries(given.headers || {})))
const server = http.createServer((request, reply) => {
  const name = decodeURIComponent(request.url.split('?')[0]).slice(1) || 'index', file = [name, name + '.html'].map(n => path.join(given.site, n)).find(f => fs.existsSync(f) && fs.statSync(f).isFile())
  if (!file) return reply.writeHead(404, headers).end('Not Found')
  reply.writeHead(200, {...headers, 'content-type': KINDS[file.split('.').pop()] || 'application/octet-stream'}); fs.createReadStream(file).pipe(reply)
})
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'putright-chrome-'))
let chrome, close = () => chrome.kill()
async function main() {
  await new Promise(up => server.listen(0, '127.0.0.1', up))
  const here = `http://127.0.0.1:${server.address().port}`
  chrome = spawn(given.chrome, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${home}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-background-networking', '--disable-gpu', '--hide-scrollbars', 'about:blank'], {stdio: ['ignore', 'ignore', 'pipe']})
  const address = await new Promise((found, lost) => { let said = ''; chrome.stderr.on('data', part => { said += part; const m = said.match(/ws:\/\/\S+/); if (m) found(m[0]) }); chrome.on('exit', () => lost(new Error('Chrome ended: ' + said.slice(-500)))) })
  const socket = new WebSocket(address), waiting = new Map(), errors = [], outside = []
  let last = 0, loaded
  await new Promise(open => { socket.onopen = open })
  const ask = (method, params = {}, sessionId) => new Promise((good, bad) => { waiting.set(++last, {good, bad}); socket.send(JSON.stringify({id: last, method, params, sessionId})) })
  const listen = async session => { for (const what of ['Runtime.enable', 'Log.enable', 'Network.enable']) await ask(what, {}, session).catch(() => {}); await ask('Runtime.runIfWaitingForDebugger', {}, session).catch(() => {}) }
  close = () => ask('Browser.close').catch(() => chrome.kill())  // killed, its helpers live on for a moment and hold the files of its folder
  let session
  socket.onmessage = async ({data}) => {
    const {id, result, error, method, params, sessionId} = JSON.parse(data)
    if (id) { const w = waiting.get(id); waiting.delete(id); return error ? w.bad(new Error(error.message)) : w.good(result) }
    if (method === 'Target.attachedToTarget' && params.targetInfo.type === 'worker') listen(params.sessionId)
    if (method === 'Page.loadEventFired') loaded?.()
    if (method === 'Runtime.exceptionThrown') errors.push(params.exceptionDetails.exception?.description || params.exceptionDetails.text)
    if (method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(params.type)) errors.push(params.args.map(a => a.value ?? a.description).join(' '))
    if (method === 'Log.entryAdded' && ['error', 'warning'].includes(params.entry.level)) errors.push(`${params.entry.text} ${params.entry.url || ''}`)
    if (method === 'Network.requestWillBeSent' && !params.request.url.startsWith(here) && !/^(?:data|blob):/.test(params.request.url)) outside.push(params.request.url)
    if (method === 'Runtime.bindingCalled') { const {data: image} = await ask('Page.captureScreenshot', {format: 'png'}, session); fs.writeFileSync(given.shots[params.payload], Buffer.from(image, 'base64')); await ask('Runtime.evaluate', {expression: `shotTaken()`}, session) }
  }
  const {targetId} = await ask('Target.createTarget', {url: 'about:blank'})
  session = (await ask('Target.attachToTarget', {targetId, flatten: true})).sessionId
  await ask('Target.setAutoAttach', {autoAttach: true, waitForDebuggerOnStart: true, flatten: true}, session)
  await listen(session); await ask('Page.enable', {}, session); await ask('Runtime.addBinding', {name: 'takeShot'}, session)
  const width = given.width || 1440
  await ask('Emulation.setDeviceMetricsOverride', {width, height: given.height || 1000, deviceScaleFactor: width < 600 ? 2 : 1, mobile: width < 600}, session)
  const there = new Promise(done => { loaded = done })
  await ask('Page.navigate', {url: here + given.path}, session); await there
  const run = `(async () => { const shot = name => new Promise(done => { globalThis.shotTaken = done; takeShot(name) }), until = async (what, ms = 60000) => { for (const end = Date.now() + ms; Date.now() < end;) { const found = await what(); if (found) return found; await new Promise(r => setTimeout(r, 50)) } throw new Error('This never came: ' + what) }\n${given.then}\n})()`
  const {result, exceptionDetails} = await ask('Runtime.evaluate', {expression: run, awaitPromise: true, returnByValue: true}, session)
  if (exceptionDetails) throw new Error([exceptionDetails.exception?.description || exceptionDetails.text, ...errors].join('\n'))
  console.log(JSON.stringify({value: result.value, errors, outside}))
}
const end = code => {
  const leave = () => { try { fs.rmSync(home, {recursive: true, force: true, maxRetries: 10, retryDelay: 200}) } catch { /* the system empties its folder for such files some day */ } process.exit(code) }
  if (!chrome || chrome.exitCode !== null) return leave()
  chrome.once('exit', () => setTimeout(leave, 300)); close()
  setTimeout(() => { chrome.kill(); setTimeout(leave, 1000) }, 5000)
}
main().then(() => end(0), error => { console.error(error); end(1) })
