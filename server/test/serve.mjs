// Run the service locally on a fake database, for testing the app against it:
//   node --no-warnings server/test/serve.mjs 8799
// then start the app with KL_ONLINE_URL=http://127.0.0.1:8799
import http from "node:http";
import worker from "../src/index.js";
import { makeEnv, advance } from "./harness.mjs";

const port = Number(process.argv[2]) || 8799;
const env = makeEnv();
await advance(env, Math.floor(Date.now() / 1000));
setInterval(() => advance(env, Math.floor(Date.now() / 1000)).catch((e) => console.error(e)), 60000);
http.createServer(async (req, res) => {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const body = Buffer.concat(chunks);
  const headers = { ...req.headers };
  delete headers["accept-encoding"];
  const r = await worker.fetch(new Request("http://local" + req.url, { method: req.method, headers,
    body: ["GET", "HEAD"].includes(req.method) ? undefined : body }), env, { waitUntil() {} });
  const out = Buffer.from(await r.arrayBuffer());
  res.writeHead(r.status, { "content-type": r.headers.get("content-type") || "application/json" });
  res.end(out);
}).listen(port, "127.0.0.1", () => console.log("listening on", port));
