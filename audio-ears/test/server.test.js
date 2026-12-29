"use strict";
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const readline = require("node:readline");

let api, base, dir, requests, failures;

before(async () => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "ears-"));
  api = http.createServer((req, res) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c)).on("end", () => {
      const body = Buffer.concat(chunks);
      requests.push({ method: req.method, url: req.url, headers: req.headers, body });
      const json = (status, value) => res.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(value));
      if (failures.length) return json(...failures.shift());
      if (req.url === "/upload/v1beta/files") return res.writeHead(200, { "x-goog-upload-url": `${base}/session` }).end();
      if (req.url === "/session") return json(200, { file: { name: "files/abc", state: "PROCESSING" } });
      if (req.url === "/v1beta/files/abc") return json(200, { name: "files/abc", state: "ACTIVE", uri: "https://files/abc" });
      json(200, {
        modelVersion: "fake-model",
        candidates: [{ finishReason: "STOP", content: { parts: [{ text: "hidden", thought: true }, { text: "A dog barks at 00:02." }] } }],
      });
    });
  });
  await new Promise((r) => api.listen(0, "127.0.0.1", r));
  base = `http://127.0.0.1:${api.address().port}`;
});
after(() => {
  api.close();
  fs.rmSync(dir, { recursive: true });
});
beforeEach(() => {
  requests = [];
  failures = [];
});

function audio(name, content = "sound") {
  const file = path.join(dir, name);
  fs.writeFileSync(file, content);
  return file;
}

function client(t, env = {}) {
  const child = spawn(process.execPath, [path.join(__dirname, "../server/index.js")], {
    env: { ...process.env, GEMINI_API_KEY: "secret-key", AUDIO_EARS_MODEL: "${user_config.model}", AUDIO_EARS_API_BASE: base, AUDIO_EARS_RETRY_MS: "1", ...env },
  });
  t.after(() => child.kill());
  const waiting = new Map();
  let id = 0;
  readline.createInterface({ input: child.stdout }).on("line", (l) => {
    const m = JSON.parse(l);
    waiting.get(m.id)?.(m);
  });
  const request = (method, params) =>
    new Promise((resolve) => {
      waiting.set(++id, resolve);
      child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
    });
  const listen = async (files, question = "What is this?") => {
    const { result } = await request("tools/call", { name: "listen_to_audio", arguments: { files, question } });
    return { text: result.content[0].text, isError: !!result.isError };
  };
  return { request, listen };
}

test("speaks MCP", async (t) => {
  const c = client(t);
  const init = await c.request("initialize", { protocolVersion: "2025-06-18" });
  assert.equal(init.result.protocolVersion, "2025-06-18");
  assert.equal((await c.request("tools/list")).result.tools[0].name, "listen_to_audio");
  assert.equal((await c.request("nope")).error.code, -32601);
  assert.equal((await c.request("tools/call", { name: "nope" })).error.code, -32602);
});

test("sends the original audio bytes with the question", async (t) => {
  const { text, isError } = await client(t).listen([audio("my note.opus", "raw-bytes")], "Is she angry?");
  assert.equal(isError, false);
  assert.match(text, /A dog barks/);
  assert.doesNotMatch(text, /hidden/);
  const [req] = requests;
  assert.equal(req.url, "/v1beta/models/gemini-flash-latest:generateContent");
  assert.equal(req.headers["x-goog-api-key"], "secret-key");
  const { parts } = JSON.parse(req.body).contents[0];
  assert.equal(parts[0].inlineData.mimeType, "audio/ogg");
  assert.equal(Buffer.from(parts[0].inlineData.data, "base64").toString(), "raw-bytes");
  assert.equal(parts[1].text, "Is she angry?");
});

test("numbers several files", async (t) => {
  const { text } = await client(t).listen([audio("a.mp3"), audio("b.wav")]);
  assert.match(text, /File 1: .*a\.mp3\nFile 2: .*b\.wav/);
  assert.equal(JSON.parse(requests[0].body).contents[0].parts.length, 5);
});

test("uploads big files once and reuses them for follow-ups", async (t) => {
  const c = client(t);
  const size = 15 * 1024 * 1024;
  const file = audio("long.mp3", Buffer.alloc(size, 7));
  assert.equal((await c.listen([file])).isError, false);
  assert.equal((await c.listen([file], "And now?")).isError, false);
  const uploaded = requests.filter((r) => r.url === "/session");
  assert.equal(uploaded.length, 1);
  assert.equal(uploaded[0].body.length, size);
  assert.equal(JSON.parse(requests.at(-1).body).contents[0].parts[0].fileData.fileUri, "https://files/abc");
});

test("retries when Gemini is busy", async (t) => {
  failures = [[503, { error: { message: "busy" } }]];
  assert.equal((await client(t).listen([audio("a.mp3")])).isError, false);
  assert.equal(requests.length, 2);
});

test("explains problems without leaking the key", async (t) => {
  const c = client(t);
  assert.match((await c.listen([path.join(dir, "gone.mp3")])).text, /no file at/);
  assert.match((await c.listen([audio("secrets.txt")])).text, /not a supported audio file/);
  assert.match((await c.listen([audio("empty.mp3", "")])).text, /empty/);
  assert.match((await c.listen([])).text, /1 to 10/);
  assert.equal(requests.length, 0);
  failures = [[400, { error: { message: "API key not valid." } }]];
  const bad = await c.listen([audio("a.mp3")]);
  assert.equal(bad.isError, true);
  assert.match(bad.text, /Audio Ears settings/);
  assert.doesNotMatch(bad.text, /secret-key/);
  assert.match((await client(t, { GEMINI_API_KEY: "${user_config.gemini_api_key}" }).listen([audio("a.mp3")])).text, /No Gemini API key/);
});

test("reports blocked answers", async (t) => {
  failures = [[200, { promptFeedback: { blockReason: "SAFETY" } }]];
  assert.match((await client(t).listen([audio("a.mp3")])).text, /SAFETY/);
});
