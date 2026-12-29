// Everything about a visit stays in this browser (IndexedDB). The server keeps nothing.
const open = () => new Promise((ok, no) => {
  const r = indexedDB.open('scribeos', 1);
  r.onupgradeneeded = () => r.result.createObjectStore('visits', { keyPath: 'id' });
  r.onsuccess = () => ok(r.result);
  r.onerror = () => no(r.error);
});
const run = async (mode, fn) => {
  const db = await open();
  return new Promise((ok, no) => {
    const tx = db.transaction('visits', mode), req = fn(tx.objectStore('visits'));
    tx.oncomplete = () => { db.close(); ok(req.result); };
    tx.onerror = tx.onabort = () => { db.close(); no(tx.error); };
  });
};
export const visits = {
  all: async () => (await run('readonly', s => s.getAll())).sort((a, b) => b.created - a.created),
  save: v => run('readwrite', s => s.put(v)),
  remove: id => run('readwrite', s => s.delete(id)),
  clear: () => run('readwrite', s => s.clear()),
};
const local = (key, fallback) => ({
  get: () => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set: v => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* private mode: keep going */ } },
});
export const doctor = local('doctor', { name: 'Dr. Demo Physician', degree: 'MBBS, MD (General Medicine)', reg: 'DEMO-00000', clinic: 'Demo Clinic, Hyderabad' });
export const usuals = local('usuals', []);
