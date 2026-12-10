// Geekatplay Studio - Vladimir Chopine - geekatplay.com
"use strict";

// Plays an exported game in headless Chrome with real keyboard and touch input:
// node tools/test_runtime.cjs <exported-game-directory> [screenshot-directory]
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { browserPath, connectBrowser, createServer } = require("./validate_game.cjs");

const KEYS = { Enter: [13, "Enter"], Escape: [27, "Escape"], ArrowRight: [39, "ArrowRight"], ArrowDown: [40, "ArrowDown"], " ": [32, "Space"], m: [77, "KeyM"], i: [73, "KeyI"] };
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main(root, shots) {
  root = fs.realpathSync(path.resolve(root));
  const server = createServer(root);
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const profile = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "retro-runtime-"));
  const errors = [], external = [];
  let browser;
  try {
    // Inside the try: a missing browser must still close the server, or this process never exits.
    browser = await connectBrowser(browserPath(), profile);
    const { cdp } = browser;
    await cdp.send("Page.enable"); await cdp.send("Runtime.enable");
    await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
    cdp.on("Runtime.exceptionThrown", ({ exceptionDetails }) => errors.push(exceptionDetails.exception?.description || exceptionDetails.text));
    cdp.on("Fetch.requestPaused", ({ requestId, request }) => {
      if (!request.url.startsWith(`${origin}/`) && !request.url.startsWith("data:") && !request.url.startsWith("blob:")) {
        external.push(request.url); cdp.send("Fetch.failRequest", { requestId, errorReason: "BlockedByClient" }).catch(() => {}); return;
      }
      if (new URL(request.url).pathname !== "/runtime.js") { cdp.send("Fetch.continueRequest", { requestId }).catch(() => {}); return; }
      // Expose the game object to the test; the runtime itself is unchanged.
      const body = "const NativeGame = Phaser.Game; Phaser.Game = class extends NativeGame { constructor(config) { super(config); window.testGame = this; } };\n"
        + fs.readFileSync(path.join(root, "runtime.js"), "utf8");
      cdp.send("Fetch.fulfillRequest", { requestId, responseCode: 200, responseHeaders: [{ name: "Content-Type", value: "text/javascript" }], body: Buffer.from(body).toString("base64") }).catch(() => {});
    });
    await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
    const evaluate = expression => cdp.evaluate(expression);
    const waitFor = async (expression, timeout = 15000) => {
      for (const end = Date.now() + timeout; Date.now() < end; await delay(50)) if (await evaluate(expression)) return;
      throw new Error(`Timed out waiting for ${expression}`);
    };
    const active = key => waitFor(`window.testGame?.scene.isActive(${JSON.stringify(key)})`);
    await cdp.send("Page.navigate", { url: origin }); await active("Title"); await delay(400);
    const genre = await evaluate("window.testGame.cache.json.get('game').genre"), shooter = genre === "shooter", topdown = genre === "topdown", dungeon = genre === "dungeon";
    const scene = shooter ? "Shooter" : "Play";
    const key = async (name, type) => {
      const [code, keyCode] = KEYS[name];
      await cdp.send("Input.dispatchKeyEvent", { type, key: name, code: keyCode, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code });
    };
    const press = async name => { await key(name, "keyDown"); await delay(60); await key(name, "keyUp"); await delay(120); };
    const hold = async (name, ms) => { await key(name, "keyDown"); await delay(ms); await key(name, "keyUp"); };
    const play = () => evaluate(`(() => { const s = window.testGame.scene.getScene('${scene}'), h = s.hero; return { x: h.x, y: h.y, paused: s.paused, intro: !!s.intro, time: s.elapsed, hud: s.hud.text, shots: s.missiles ? s.missiles.length : s.shots.length ?? s.shots.getLength(), touch: s.children.list.filter(o => o.type === 'Arc' && o.input).length }; })()`);
    let shot = 0;
    const screenshot = async name => {
      if (!shots) return;
      fs.mkdirSync(shots, { recursive: true });
      const image = await cdp.send("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(shots, `${String(++shot).padStart(2, "0")}-${name}.png`), Buffer.from(image.data, "base64"));
    };
    const check = async (name, work) => { await work(); process.stdout.write(`PASS ${name}\n`); };

    await screenshot("title");
    await check("title starts the intro story, world story and level card", async () => {
      await press("Enter"); await active("Story"); await screenshot("story-intro");
      const pages = await evaluate("window.testGame.scene.getScene('Story').story.pages.length");
      for (let page = 0; page < pages; page++) await press("Enter");
      await waitFor("window.testGame.scene.getScene('Story').story.heading.startsWith('World 1')"); await delay(200); await screenshot("story-world");
      await press("Escape"); await active(scene); await delay(300); await screenshot("level-card");
      assert.equal((await play()).intro, true);
      await press("Enter"); assert.equal((await play()).intro, false);
    });
    if (shooter) await check("keyboard flying, firing, power-ups that grow the craft, and HUD", async () => {
      const before = await play(); await hold("ArrowRight", 500);
      assert.ok((await play()).x > before.x + 60);
      await key(" ", "keyDown"); await delay(400); assert.ok((await play()).shots > 0); await screenshot("gameplay");
      assert.equal(await evaluate("(() => { const s = window.testGame.scene.getScene('Shooter'); for (const kind of ['power', 'power', 'power', 'power', 'option', 'option', 'shield']) s.take(kind); return s.hero.texture.key; })()"), "hero_3");
      await delay(500); await screenshot("powered-up"); await key(" ", "keyUp");
      assert.match((await play()).hud, /SCORE \d+[\s\S]*WORLD 1-1[\s\S]*LIVES \d/);
    });
    else if (topdown) await check("keyboard walking in eight directions, shooting and HUD", async () => {
      const before = await play(); await hold("ArrowRight", 500);
      const moved = await play(); assert.ok(moved.x > before.x + 40);
      await hold("ArrowDown", 400); assert.ok((await play()).y > moved.y + 30);
      await evaluate("window.testGame.scene.getScene('Play').openChest({ contents: 'weapon:blaster', setTexture() {} })");
      await key(" ", "keyDown"); await delay(300); assert.ok((await play()).shots > 0); await screenshot("gameplay"); await key(" ", "keyUp");
      assert.match((await play()).hud, /SCORE \d+ .*WORLD 1-1 .*LIVES \d/);
    });
    else await check("keyboard run, jump and HUD", async () => {
      const before = await play(); await hold("ArrowRight", 700);
      assert.ok((await play()).x > before.x + 60);
      await waitFor("window.testGame.scene.getScene('Play').hero.body.blocked.down");
      await key(" ", "keyDown"); await waitFor("window.testGame.scene.getScene('Play').hero.body.velocity.y < -200", 1500); await key(" ", "keyUp");
      await delay(500); await screenshot("gameplay");
      assert.match((await play()).hud, /SCORE \d+ .*WORLD 1-1 .*LIVES \d/);
    });
    if (dungeon || topdown) await check("armor from chests shows on the inventory paper doll and the menu pauses play", async () => {
      assert.equal(await evaluate(`(() => { const play = window.testGame.scene.getScene('Play');
        for (const name of ["helmet", "body", "shield"]) play.openChest({ contents: "armor:" + name, setTexture() {} });
        return play.armorPoints; })()`), 3);
      await press("i"); await delay(200); await screenshot("inventory");
      assert.ok(await evaluate("!!window.testGame.scene.getScene('Play').inventory"));
      const paused = await play(); await delay(300); assert.equal((await play()).time, paused.time);
      await press("i"); assert.ok(await evaluate("!window.testGame.scene.getScene('Play').inventory"));
    });
    await check("pause freezes simulation time", async () => {
      await press("Escape"); const paused = await play(); assert.equal(paused.paused, true); await screenshot("pause");
      await delay(400); assert.equal((await play()).time, paused.time);
      await press("Escape"); await delay(150); assert.ok((await play()).time > paused.time);
    });
    await check("level select, settings and return to title", async () => {
      await press("Escape"); await press("m"); await active("Title");
      for (const _ of [0, 1]) await press("ArrowDown");
      await press("Enter"); await active("Select"); await delay(200); await screenshot("select");
      await press("Escape"); await active("Title");
      for (const _ of [0, 1, 2]) await press("ArrowDown");
      await press("Enter"); await active("Settings"); await delay(200); await screenshot("settings");
      await press("Escape"); await active("Title");
    });
    await check("guardian level, ending story and credits", async () => {
      const last = await evaluate("window.testGame.cache.json.get('game').worlds.flatMap(world => world.levels).length - 1");
      await evaluate(`void window.testGame.scene.getScene('Title').scene.start('${scene}', { index: ${last} })`); await active(scene); await press("Enter");
      await evaluate(shooter ? "(() => { const s = window.testGame.scene.getScene('Shooter'); s.waves = []; s.pending = []; s.distance = s.level.length; s.invulnerable = 1e9; })()"
        : topdown ? "(() => { const s = window.testGame.scene.getScene('Play'); s.hero.setPosition(s.guardian.x, s.guardian.y + 120); })()"
        : "(() => { const s = window.testGame.scene.getScene('Play'); s.hero.setPosition(s.guardian.x - 300, 500); })()");
      await delay(shooter ? 3500 : 900); await screenshot("guardian");
      assert.ok(await evaluate(`window.testGame.scene.getScene('${scene}').taunted`));
      await evaluate(`void window.testGame.scene.getScene('${scene}').scene.start('Result', { index: ${last}, lost: false })`); await active("Result"); await delay(200); await screenshot("complete");
      await press("Enter"); await active("Story"); await delay(200); await screenshot("ending");
      await press("Escape"); await active("Credits"); await delay(1200); await screenshot("credits");
      await press("Enter"); await active("Title");
    });
    await check("touch controls move the hero", async () => {
      await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
      await cdp.send("Page.reload"); await active("Title");
      await evaluate(`void window.testGame.scene.getScene('Title').scene.start('${scene}', { index: 0 })`); await active(scene);
      await delay(300); assert.equal((await play()).touch, shooter ? 2 : topdown ? 7 : dungeon ? 6 : 5);
      const rect = await evaluate("(() => { const r = document.querySelector('canvas').getBoundingClientRect(); return { x: r.x, y: r.y, scale: r.width / 960 }; })()");
      const at = (x, y) => [{ x: rect.x + x * rect.scale, y: rect.y + y * rect.scale, id: 1 }];
      await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: shooter ? at(480, 300) : at(890, 472) });
      await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      await waitFor(`!window.testGame.scene.getScene('${scene}').intro`);
      const before = await play();
      if (shooter) {
        // Dragging in the playfield flies the craft by the same distance.
        await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: at(480, 400) });
        for (let x = 500; x <= 600; x += 20) { await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: at(x, 400) }); await delay(50); }
        await delay(300);
      } else { await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: topdown ? at(196, 432) : at(180, 472) }); await delay(700); }
      await screenshot("touch");
      await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      assert.ok((await play()).x > before.x + 60);
    });
    assert.deepEqual(errors, [], "No browser runtime errors");
    assert.deepEqual(external, [], "No external requests");
    process.stdout.write("PASS runtime play test\n");
  } finally {
    if (browser) { browser.cdp.close(); browser.child.kill(); }
    await new Promise(resolve => server.close(resolve));
    for (let attempt = 0; attempt < 10; attempt++) {
      try { fs.rmSync(profile, { recursive: true, force: true }); break; } catch (_) { await delay(100); }
    }
  }
}

if (!process.argv[2]) { process.stderr.write("Usage: node tools/test_runtime.cjs <exported-game-directory> [screenshot-directory]\n"); process.exitCode = 2; }
else main(process.argv[2], process.argv[3]).catch(error => { process.stderr.write(`${error.stack}\n`); process.exitCode = 1; });
