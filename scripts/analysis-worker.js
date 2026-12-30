// A fresh worker owns each review. No file or extracted text goes into a request.
import { loadPyodide } from './runtime/pyodide.mjs';

async function start() {
  const [python, response] = await Promise.all([
    loadPyodide({ indexURL: new URL('./runtime/', self.location.href).href }),
    fetch('./analysis.zip'),
  ]);
  if (!response.ok) throw new Error('Could not load analysis files.');
  python.unpackArchive(await response.arrayBuffer(), 'zip');
  return python.runPython('from browser_analysis import BrowserAnalysis\nBrowserAnalysis().handle');
}

let handle;
self.onmessage = async ({ data }) => {
  try {
    handle ??= await start();
    const read = async file => file ? new Uint8Array(await file.arrayBuffer()) : undefined;
    const result = handle(await read(data.resume), await read(data.jd_file),
      data.jd_text || '', data.target_role, data.review);
    self.postMessage(JSON.parse(result));
  } catch {
    self.postMessage({ error: 'Could not run the browser analysis. Check your connection and try again in a recent browser.', failed: true });
  }
};
