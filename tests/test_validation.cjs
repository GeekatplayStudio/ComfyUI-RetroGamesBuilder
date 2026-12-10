// Geekatplay Studio - Vladimir Chopine - geekatplay.com
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { contentHash, createServer } = require("../tools/validate_game.cjs");

test("validation evidence does not change the content fingerprint; asset edits do", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "retro-hash-test-"));
  try {
    fs.writeFileSync(path.join(root, "game.json"), '{"id":"one"}');
    fs.mkdirSync(path.join(root, "assets"));
    fs.writeFileSync(path.join(root, "assets", "hero.png"), "pixels");
    const hash = contentHash(root);
    fs.writeFileSync(path.join(root, "validation.json"), '{"passed":true}');
    fs.writeFileSync(path.join(root, "replays.json"), '[]');
    fs.writeFileSync(path.join(root, "keep.txt"), "unrelated user file");
    fs.writeFileSync(path.join(root, "game.json"), '{"id":"one","status":"draft","validation":{"passed":true},"replays":[]}');
    assert.equal(contentHash(root), hash);
    fs.writeFileSync(path.join(root, "assets", "hero.png"), "changed pixels");
    assert.notEqual(contentHash(root), hash);
  } finally {
    assert.equal(path.dirname(fs.realpathSync(root)), fs.realpathSync(os.tmpdir()));
    assert.ok(path.basename(root).startsWith("retro-hash-test-"));
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("validation server serves only files inside the export directory", async () => {
  const parent = fs.mkdtempSync(path.join(os.tmpdir(), "retro-server-test-"));
  const root = path.join(parent, "game");
  fs.mkdirSync(root);
  fs.writeFileSync(path.join(root, "index.html"), "local game");
  fs.writeFileSync(path.join(parent, "private.txt"), "private");
  const server = createServer(root);
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  try {
    const origin = `http://127.0.0.1:${server.address().port}`;
    assert.equal(await (await fetch(origin)).text(), "local game");
    assert.equal((await fetch(`${origin}/..%5cprivate.txt`)).status, 404);
    assert.equal((await fetch(`${origin}/%00`)).status, 404);
    assert.equal((await fetch(`${origin}/missing.png`)).status, 404);
  } finally {
    await new Promise(resolve => server.close(resolve));
    assert.equal(path.dirname(fs.realpathSync(parent)), fs.realpathSync(os.tmpdir()));
    assert.ok(path.basename(parent).startsWith("retro-server-test-"));
    fs.rmSync(parent, { recursive: true, force: true });
  }
});
