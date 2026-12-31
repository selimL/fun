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
  const call = async (name, args) => {
    const { result } = await request("tools/call", { name, arguments: args });
    return { text: result.content[0].text, isError: !!result.isError };
  };
  const listen = (files, question = "What is this?") => call("listen_to_audio", { files, question });
  const watch = (video, more) => call("watch_video", { video, question: "What happens?", ...more });
  return { request, listen, watch };
}

test("speaks MCP", async (t) => {
  const c = client(t);
  const init = await c.request("initialize", { protocolVersion: "2025-06-18" });
  assert.equal(init.result.protocolVersion, "2025-06-18");
  assert.deepEqual((await c.request("tools/list")).result.tools.map((t) => t.name), ["listen_to_audio", "watch_video"]);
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
  assert.match((await c.listen([audio("secrets.txt")])).text, /not a supported file/);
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

const sentParts = () => JSON.parse(requests.at(-1).body).contents[0].parts;

test("watches YouTube links in every common form", async (t) => {
  const c = client(t);
  for (const link of [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&t=30s",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "https://m.youtube.com/shorts/dQw4w9WgXcQ",
    "youtube.com/live/dQw4w9WgXcQ",
  ]) {
    assert.equal((await c.watch(link)).isError, false, link);
    assert.deepEqual(sentParts()[0], { fileData: { fileUri: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" } });
  }
});

test("watches only the part that was asked for", async (t) => {
  await client(t).watch("https://youtu.be/dQw4w9WgXcQ", { start: "03:20", end: "1:03:20" });
  const parts = sentParts();
  assert.deepEqual(parts[0].videoMetadata, { startOffset: "200s", endOffset: "3800s" });
  assert.match(parts[1].text, /from 03:20 to 1:03:20/);
  assert.equal(parts[2].text, "What happens?");
});

test("sends video files, uploading big ones", async (t) => {
  const c = client(t);
  await c.watch(audio("clip.mov", "frames"), { start: "0:00" });
  assert.equal(sentParts()[0].inlineData.mimeType, "video/quicktime");
  assert.deepEqual(sentParts()[0].videoMetadata, { startOffset: "0s" });
  await c.watch(audio("film.webm", Buffer.alloc(15 * 1024 * 1024)));
  assert.deepEqual(sentParts()[0].fileData, { mimeType: "video/webm", fileUri: "https://files/abc" });
});

test("explains video problems", async (t) => {
  const c = client(t);
  const link = "https://youtu.be/dQw4w9WgXcQ";
  assert.match((await c.watch("https://vimeo.com/123")).text, /Only links to single YouTube videos/);
  assert.match((await c.watch("https://youtube.com.evil.test/watch?v=dQw4w9WgXcQ")).text, /Only links/);
  assert.match((await c.watch("https://www.youtube.com/playlist?list=PL123")).text, /Only links/);
  assert.match((await c.watch(link, { start: "soon" })).text, /must be a time/);
  assert.match((await c.watch(link, { start: "2:00", end: "1:00" })).text, /later than/);
  assert.match((await c.watch(audio("song.mp3"))).text, /not a supported file/);
  assert.equal(requests.length, 0);
  failures = [[403, { error: { message: "The caller does not have permission" } }]];
  assert.match((await c.watch(link)).text, /only watch public YouTube videos/);
});
