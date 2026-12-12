// Drive the service in tests: env with a fake D1, and helpers to call it with a chosen clock.
import worker from "../src/index.js";
import { makeDB } from "./d1shim.mjs";

export function makeEnv(extra = {}) {
  return { DB: makeDB(), ADMIN_KEY: "test", ALLOW_SQL: "1", MIN_GAME_S: "0", ...extra };
}
export async function call(env, path, body, { token, now } = {}) {
  const realNow = Date.now;
  if (now) Date.now = () => now * 1000;
  try {
    const headers = { "content-type": "application/json", "x-admin-key": "test" };
    if (token) headers.authorization = "Bearer " + token;
    const req = new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
    const res = await worker.fetch(req, env, { waitUntil() {} });
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.arrayBuffer();
    return { status: res.status, data };
  } finally { Date.now = realNow; }
}
export const sql = (env, q, ...p) => env.DB.raw.prepare(q).all(...p).map((r) => ({ ...r }));
// Run the ladder forward to `until` (unix seconds), a day at a time.
export async function advance(env, until, stepsPerCall = 1440) {
  for (;;) {
    const r = await call(env, "/admin/tick", { now: until, steps: stepsPerCall });
    if (r.status !== 200) throw new Error(JSON.stringify(r.data));
    if (r.data.steps === 0 || r.data.behind === 0) return r.data;
  }
}
