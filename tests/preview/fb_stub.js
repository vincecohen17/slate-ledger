// Preview stub for site/js/fb.js: the same exports, answered from two local JSON files (never committed):
//   /__data/rt.json  {"pre": {...}, "live": {...}}   the Realtime Database tree (strings, as the engine publishes them)
//   /__data/fs.json  {"bets": {id: doc}, "settings": {"owner": {...}}, ...}   Firestore collections
// Writes go nowhere. Used by tests/preview/serve.py only; the real site never loads this file.
const T = { rt: {}, fs: {} };
const j = (u) => fetch(u).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
const ready = Promise.all([j("/__data/rt.json"), j("/__data/fs.json")]).then(([rt, fs]) => { T.rt = rt || {}; T.fs = fs || {}; });
const at = (o, path) => path.split("/").filter(Boolean).reduce((x, k) => (x == null ? x : x[k]), o);

export const auth = { currentUser: { uid: "preview", email: "preview@local" } };
export const db = {}, rtdb = {};
export class GoogleAuthProvider {}
export const signInWithPopup = async () => {}, signInWithRedirect = async () => {}, signOut = async () => {};
export const onAuthStateChanged = (_a, fn) => { ready.then(() => fn(auth.currentUser)); };
export const doc = (_db, col, id) => ({ col, id });
export const collection = (_db, name) => ({ name });
export const query = (c) => c, where = () => ({});
export const getDocs = async () => ({ docs: [], forEach() {} });
export const setDoc = async () => {}, deleteDoc = async () => {}, rupdate = async () => {};
export const rref = (_db, path) => ({ path });
export const onValue = (ref, fn) => { ready.then(() => fn({ val: () => at(T.rt, ref.path) ?? null })); return () => {}; };
export const onSnapshot = (ref, fn) => {
  ready.then(() => {
    if (ref.name) {
      const docs = Object.entries(T.fs[ref.name] || {}).map(([id, d]) => ({ type: "added", doc: { id, data: () => d } }));
      fn({ docChanges: () => docs, forEach: (f) => docs.forEach((c) => f(c.doc)), docs: docs.map((c) => c.doc) });
    } else {
      const d = (T.fs[ref.col] || {})[ref.id];
      fn({ exists: () => d != null, data: () => d, id: ref.id });
    }
  });
  return () => {};
};
