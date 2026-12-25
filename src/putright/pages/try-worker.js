/* The checks of Putright in the visitor's browser. Python runs in a thread of its own, so the page stays awake, and the page can end it if a check takes too long.
   It reads files of this site and nothing else, and it sends nothing. What it runs is by_code.py and fact_gate.py of the program, as try_it.py packed them. */
import {loadPyodide} from './python/pyodide.mjs'

const here = name => new URL(name, import.meta.url)
const file = name => fetch(here('checks/' + name))
/* The page is told how much of Python is here, so that it can say so. It hears at once of a file that does not come: Pyodide would wait for it for ever */
const load = self.fetch, lost = error => { postMessage({failed: String(error)}); return error }
let came = 0
self.fetch = async (...asked) => {
  const reply = await load(...asked).catch(error => { throw lost(error) })
  if (!reply.ok) throw lost(new Error(`${reply.url}: ${reply.status}`))
  const from = reply.body.getReader()
  return new Response(new ReadableStream({
    async pull(on) {
      const {done, value} = await from.read().catch(error => { throw lost(error) })
      if (done) return on.close()
      postMessage({came: came += value.byteLength}); on.enqueue(value)
    }
  }), {headers: reply.headers})
}
async function start() {
  new WebAssembly.Module(Uint8Array.of(0, 97, 115, 109, 1, 0, 0, 0))  // an empty program. Where a browser forbids it this fails at once, and Pyodide would wait for ever
  const [python, about] = await Promise.all([loadPyodide({indexURL: here('python/').href}), file('try.json').then(r => r.text())])
  python.FS.mkdirTree('/checks/putright')
  await Promise.all(JSON.parse(about).modules.map(async name => python.FS.writeFile(`/checks/putright/${name}.py`, new Uint8Array(await (await file(name + '.py.txt')).arrayBuffer()))))
  python.runPython('import sys; sys.path.insert(0, "/checks"); from putright.by_code import reader')
  return python.globals.get('reader')(about)
}
const ready = start()
ready.then(() => postMessage({ready: true}), error => postMessage({failed: String(error)}))
onmessage = async ({data}) => {
  const check = await ready, began = performance.now()
  try { postMessage({id: data.id, said: JSON.parse(check(data.about, data.answer)), ms: performance.now() - began}) } catch (error) { postMessage({id: data.id, failed: String(error)}) }
}
