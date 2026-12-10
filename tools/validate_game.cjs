// Geekatplay Studio - Vladimir Chopine - geekatplay.com
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const http = require("node:http");
const crypto = require("node:crypto");
const { spawn } = require("node:child_process");

function browserPath() {
  const choices = [process.env.RETRO_BROWSER,
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"];
  const found = choices.find(file => file && fs.existsSync(file));
  if (!found) throw new Error("Install Chrome/Chromium or set RETRO_BROWSER to its executable path.");
  return found;
}

function contentHash(root) {
  const digest = crypto.createHash("sha256");
  const game = JSON.parse(fs.readFileSync(path.join(root, "game.json"), "utf8"));
  delete game.status; delete game.validation; delete game.replays;
  digest.update(JSON.stringify(game));
  const hashFile = file => {
    digest.update(path.relative(root, file).replaceAll("\\", "/"));
    digest.update(fs.readFileSync(file));
  };
  const visit = directory => {
    for (const entry of fs.readdirSync(directory, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      const file = path.join(directory, entry.name);
      if (entry.isSymbolicLink()) throw new Error(`Validation does not follow symlinks: ${file}`);
      if (entry.isDirectory()) visit(file);
      else hashFile(file);
    }
  };
  for (const name of ["index.html", "runtime.js"]) if (fs.existsSync(path.join(root, name))) hashFile(path.join(root, name));
  for (const name of ["assets", "vendor", "audio", "fonts"]) if (fs.existsSync(path.join(root, name))) visit(path.join(root, name));
  return digest.digest("hex");
}

function createServer(root) {
  const types = { ".html": "text/html", ".js": "text/javascript", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2", ".wav": "audio/wav", ".mp3": "audio/mpeg" };
  return http.createServer((request, response) => {
    let file;
    try {
      const relative = decodeURIComponent(new URL(request.url, "http://localhost").pathname).replace(/^\/+/, "") || "index.html";
      file = path.resolve(root, relative);
      const contained = path.relative(root, file);
      if (contained.startsWith("..") || path.isAbsolute(contained) || !fs.statSync(file).isFile()) throw new Error("Missing file");
      const real = path.relative(fs.realpathSync(root), fs.realpathSync(file));
      if (real.startsWith("..") || path.isAbsolute(real)) throw new Error("Invalid file path");
    } catch (_) { response.writeHead(404); response.end("Not found"); return; }
    response.writeHead(200, { "Content-Type": types[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
    fs.createReadStream(file).pipe(response);
  });
}

class CDP {
  constructor(socket) {
    this.socket = socket; this.next = 0; this.pending = new Map(); this.listeners = new Map();
    socket.addEventListener("message", event => {
      const message = JSON.parse(String(event.data));
      if (message.id) {
        const request = this.pending.get(message.id);
        if (!request) return;
        this.pending.delete(message.id); clearTimeout(request.timer);
        if (message.error) request.reject(new Error(message.error.message)); else request.resolve(message.result);
      } else for (const listener of this.listeners.get(message.method) || []) listener(message.params);
    });
    socket.addEventListener("close", () => {
      for (const request of this.pending.values()) { clearTimeout(request.timer); request.reject(new Error("Browser connection closed")); }
      this.pending.clear();
    });
  }
  on(name, listener) { this.listeners.set(name, [...(this.listeners.get(name) || []), listener]); }
  send(method, params = {}, timeout = 30000) {
    const id = ++this.next;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error(`Browser timed out: ${method}`)); }, timeout);
      this.pending.set(id, { resolve, reject, timer });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }
  async evaluate(expression, timeout = 30000) {
    const result = await this.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true }, timeout);
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result.value;
  }
  close() { this.socket.close(); }
}

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function connectBrowser(executable, profile) {
  const child = spawn(executable, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
    "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-component-update",
    "--disable-sync", "--disable-extensions", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required", "about:blank"],
    { windowsHide: true, stdio: ["ignore", "ignore", "pipe"] });
  let failure = "";
  child.on("error", error => { failure = error.message; });
  child.stderr.on("data", data => { failure = (failure + data.toString()).slice(-4000); });
  const portFile = path.join(profile, "DevToolsActivePort");
  try {
    for (let attempt = 0; !fs.existsSync(portFile); attempt++) {
      if (attempt >= 100 || child.exitCode !== null) throw new Error(`Could not launch headless browser: ${failure}`);
      await delay(100);
    }
    const port = Number(fs.readFileSync(portFile, "utf8").split("\n")[0]);
    const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    const target = targets.find(value => value.type === "page");
    const socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { socket.addEventListener("open", resolve, { once: true }); socket.addEventListener("error", reject, { once: true }); });
    return { child, cdp: new CDP(socket) };
  } catch (error) { child.kill(); throw error; }
}

// This controller only supplies ordinary player inputs. Completion is decided by the runtime.
async function attemptRoute(index, checkpoint, variant) {
  const api = window.retroValidation;
  let state = await api.start(index, checkpoint);
  const level = api.levels[index];
  const groundY = 576;
  const floor = new Set(level.tiles.filter(tile => tile[2] === "ground" && tile[1] === groundY).map(tile => tile[0]));
  const hazards = level.tiles.filter(tile => tile[2] === "hazard");
  const raised = level.tiles.filter(tile => tile[2] === "ground" && tile[1] < groundY);
  const dungeon = Array.isArray(level.chests);
  const frames = [], events = [], trace = [];
  let held = 0, previousJump = false, previous = state, stuck = 0, airborne = false, previousNext = false, previousPotion = false;
  let lastEvent = "";
  const horizon = 5400;
  for (let frame = 0; frame < horizon; frame++) {
    if (state.finished) return { passed: true, frames, events, final: state, ticks: frame };
    if (state.dead || state.lives < 3) return { passed: false, reason: "Player died", final: state, ticks: frame, trace };
    const x = state.x, bottom = state.body?.bottom ?? state.y + 32;
    const waiting = variant >= 5 && frame < (variant - 4) * 20;
    const live = (state.enemies || []).filter(enemy => enemy.active !== false && enemy.alive !== false && enemy.hp !== 0);
    const guardian = live.find(enemy => enemy.kind === "guardian");
    let direction = 1;
    if (guardian && x > guardian.x + 38) direction = -1;
    const distance = (objectX) => (objectX - x) * direction;
    const speed = Math.max(150, Math.abs(state.vx || 0));
    const look = 62 + variant * 8 + speed * 0.08;
    const nextColumn = Math.floor((x + direction * (look - 15)) / 32) * 32;
    const pit = !floor.has(nextColumn) && x < level.width - 128;
    const hazard = hazards.some(tile => distance(tile[0] + 16) > -16 && distance(tile[0] + 16) < look && tile[1] + 32 >= bottom - 16 && tile[1] < bottom + 32);
    const top = state.body?.top ?? state.y - 24;
    const wall = raised.some(tile => distance(tile[0] + 16) > 0 && distance(tile[0] + 16) < look + 12 && tile[1] < bottom - 2 && tile[1] + 32 > top + 2);
    const threat = live.find(enemy => distance(enemy.x) > -24 && distance(enemy.x) < look + (enemy.kind === "guardian" ? 30 : 0) && (enemy.top ?? enemy.y - 6) <= bottom + 35 && (enemy.bottom ?? enemy.y + 32) > state.y - 50);
    const shootable = enemy => (enemy.top ?? enemy.y - 6) < state.y + 6 && (enemy.bottom ?? enemy.y + 32) > state.y - 6;
    const grounded = state.grounded;
    const blocked = Math.abs(x - previous.x) < 0.12 && direction !== 0;
    stuck = blocked && !waiting ? stuck + 1 : 0;
    // Landing ends a held jump so the next obstacle gets a fresh press.
    if (!grounded) airborne = true; else if (airborne) { airborne = false; held = 0; }
    let jump = held > 0;
    // Dungeon heroes stand and fight, jumping only over a monster that is already on top of them.
    const dodge = threat && (dungeon ? Math.abs(threat.x - x) < 40 + variant * 4 : !state.firePower || variant < 2 || !shootable(threat));
    if (!waiting && grounded && !previousJump && (pit || hazard || wall || dodge || stuck > 20)) { held = 28 + variant * 2; jump = true; }
    if (held > 0) held--;
    // Slow down over a guardian so descent lands on its body rather than passing it.
    if (guardian && Math.abs(guardian.x - x) < 90 && !grounded) {
      const projected = x + (state.vx || 0) * 0.1;
      direction = projected > guardian.x + 12 ? -1 : projected < guardian.x - 12 ? 1 : 0;
    }
    if (variant >= 2 && state.firePower && grounded) {
      const target = live.find(enemy => distance(enemy.x) > 35 && distance(enemy.x) < 300 && shootable(enemy));
      if (target && !hazard && !pit) { direction = 0; stuck = 0; }
    }
    if (variant >= 5 && !grounded && state.vy > 0 && bottom > groundY - 75 && (pit || hazard)) direction = -1;
    let fire = true, next = false, potion = false;
    if (dungeon) {
      // Pick the weapon for the nearest danger, turn to face it and hold position while attacking.
      const nearest = list => list.sort((a, b) => Math.abs(a.x - x) - Math.abs(b.x - x))[0];
      const ghost = nearest(live.filter(enemy => enemy.kind === "ghost" && Math.abs(enemy.x - x) < 280 && Math.abs(enemy.y - state.y) < 100));
      const foe = nearest(live.filter(enemy => enemy.kind !== "ghost" && shootable(enemy) && distance(enemy.x) > -40 && distance(enemy.x) < 480));
      let want = state.weapon;
      if (ghost && state.weapons.includes("spirit")) want = "spirit";
      else if (foe) want = ["laser", "blaster", ...(state.ammo > 0 ? ["throwable"] : []), "blade"].find(name => state.weapons.includes(name));
      next = want !== state.weapon && !previousNext;
      const target = want === "spirit" ? ghost : foe;
      const reach = { spirit: 260, blade: 64, blaster: 460, laser: 460, throwable: 240 }[state.weapon];
      fire = !next && !!target && Math.abs(target.x - x) < reach;
      if (fire && grounded && !jump) { const side = Math.sign(target.x - x) || 1; direction = side !== state.facing ? side : 0; stuck = 0; }
      potion = state.hp <= 2 && state.potions > 0 && !previousPotion;
    }
    const input = { left: !waiting && direction < 0, right: !waiting && direction > 0, jump: !waiting && jump,
      run: variant < 2 && (!guardian || Math.abs(guardian.x - x) > 220), fire, next, potion };
    if (frame % 5 === 0) { trace.push([frame, Math.round(x), Math.round(state.y), Math.round(state.vy), !!grounded, jump, !!pit, !!hazard, threat?.kind || ""]); if (trace.length > 20) trace.shift(); }
    const mask = Number(input.left) | Number(input.right) << 1 | Number(input.jump) << 2 | Number(input.run) << 3 | Number(input.fire) << 4
      | Number(input.next) << 5 | Number(input.potion) << 6;
    if (frames.length && frames.at(-1)[0] === mask) frames.at(-1)[1]++; else frames.push([mask, 1]);
    previous = state;
    state = await api.step(input);
    previousJump = input.jump; previousNext = input.next; previousPotion = input.potion;
    const event = JSON.stringify([!!state.checkpoint, state.enemies?.filter(enemy => enemy.active !== false && enemy.alive !== false && enemy.hp !== 0).length, state.score, state.dead, state.finished]);
    if (event !== lastEvent) { events.push([frame, Math.round(state.x * 100) / 100, Math.round(state.y * 100) / 100, event]); lastEvent = event; }
    if (stuck > 240) return { passed: false, reason: "Controller could not pass an obstacle", final: state, ticks: frame };
  }
  return { passed: false, reason: "Controller exhausted 90 seconds of simulation", final: state, ticks: horizon };
}

// Shooter controller: always fires, and each frame picks the move whose next half second stays clearest of bullets and
// flying enemies while lining up under a target. It launches a bomb only when a hit is unavoidable.
async function attemptShooter(index, checkpoint, variant) {
  const api = window.retroValidation;
  let state = await api.start(index, checkpoint);
  const level = api.levels[index];
  const frames = [], events = [], trace = [];
  const margin = 6 + (variant % 3) * 4, preferY = 440 - Math.floor(variant / 3) * 60;
  const clampX = x => Math.min(748, Math.max(212, x)), clampY = y => Math.min(510, Math.max(40, y));
  const moves = [];
  for (const dx of [-1, 0, 1]) for (const dy of [-1, 0, 1]) for (const slow of [false, true]) moves.push([dx, dy, slow]);
  const horizon = Math.ceil(((level.length - (checkpoint ? level.checkpoint : 0)) / level.speed + 90) * 60);
  let previousBomb = false, lastEvent = "";
  for (let frame = 0; frame < horizon; frame++) {
    if (state.finished) return { passed: true, frames, events, final: state, ticks: frame };
    if (state.dead || state.lives < 3) return { passed: false, reason: "Player died", final: state, ticks: frame, trace };
    const hazards = [...state.bullets.map(bullet => ({ ...bullet, r: 5 })),
      ...state.enemies.filter(enemy => enemy.kind !== "turret").map(enemy => ({ x: enemy.x, y: enemy.y, vx: enemy.vx, vy: enemy.vy, r: enemy.r * 0.7 }))]
      .filter(hazard => Math.abs(hazard.x - state.x) < 260 && Math.abs(hazard.y - state.y) < 260);
    const item = state.items.filter(item => item.y < state.y + 20).sort((a, b) => Math.abs(a.x - state.x) - Math.abs(b.x - state.x))[0];
    const foes = state.enemies.filter(enemy => enemy.y > 0 && enemy.y < state.y - 60);
    const target = item?.x ?? foes.sort((a, b) => b.y - a.y)[0]?.x ?? 480;
    let best = null;
    for (const [dx, dy, slow] of moves) {
      const step = (slow ? 150 : 300) / 60 * (dx && dy ? Math.SQRT1_2 : 1);
      let cost = 0, hit = Infinity;
      for (let t = 2; t <= 30; t += 2) {
        const x = clampX(state.x + dx * step * t), y = clampY(state.y + dy * step * t);
        for (const hazard of hazards) {
          const gap = Math.hypot(hazard.x + hazard.vx / 60 * t - x, hazard.y + hazard.vy / 60 * t - y) - hazard.r - 6;
          if (gap < margin) { cost += (margin - gap) * 40 / t; if (gap < 0) hit = Math.min(hit, t); }
        }
      }
      const x = clampX(state.x + dx * step * 12), y = clampY(state.y + dy * step * 12);
      cost += Math.abs(x - target) * 0.02 + Math.abs(y - preferY) * 0.01;
      if (!best || cost < best.cost) best = { dx, dy, slow, cost, hit };
    }
    const bomb = best.hit <= 8 && state.bombs > 0 && !previousBomb && !state.invulnerable;
    const input = { left: best.dx < 0, right: best.dx > 0, up: best.dy < 0, down: best.dy > 0, run: best.slow, fire: true, bomb };
    if (frame % 5 === 0) { trace.push([frame, Math.round(state.x), Math.round(state.y), Math.round(state.distance), state.bullets.length, best.hit]); if (trace.length > 20) trace.shift(); }
    const mask = Number(input.left) | Number(input.right) << 1 | Number(input.run) << 3 | Number(input.fire) << 4
      | Number(input.up) << 7 | Number(input.down) << 8 | Number(input.bomb) << 9;
    if (frames.length && frames.at(-1)[0] === mask) frames.at(-1)[1]++; else frames.push([mask, 1]);
    state = await api.step(input);
    previousBomb = input.bomb;
    const event = JSON.stringify([state.checkpoint, state.enemies.length, state.score, state.dead, state.finished]);
    if (event !== lastEvent) { events.push([frame, Math.round(state.x * 100) / 100, Math.round(state.y * 100) / 100, event]); lastEvent = event; }
  }
  return { passed: false, reason: "Controller exhausted the stage time", final: state, ticks: horizon };
}

// Top-down controller: walks the floor grid to the next chest it needs (weapons first, then the key), then the guardian and
// the exit, and stops to turn and attack any monster it can see in reach.
async function attemptTopdown(index, checkpoint, variant) {
  const api = window.retroValidation;
  let state = await api.start(index, checkpoint);
  const level = api.levels[index], grid = level.map, columns = grid[0].length;
  const frames = [], events = [], trace = [];
  const cellOf = (x, y) => [Math.floor(x / 32), Math.floor(y / 32)];
  const floor = (x, y) => grid[y]?.[x] === ".";
  // Every floor cell joined to the goal, pointing one step closer to it.
  const fields = new Map();
  const field = ([gx, gy]) => {
    const key = gy * columns + gx;
    if (fields.has(key)) return fields.get(key);
    const next = new Map([[key, [gx, gy]]]), queue = [[gx, gy]];
    for (const [x, y] of queue) for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nx = x + dx, ny = y + dy;
      if (floor(nx, ny) && !next.has(ny * columns + nx)) { next.set(ny * columns + nx, [x, y]); queue.push([nx, ny]); }
    }
    fields.set(key, next);
    return next;
  };
  const sees = (x0, y0, x1, y1) => {
    const steps = Math.ceil(Math.hypot(x1 - x0, y1 - y0) / 12);
    for (let n = 1; n < steps; n++) { const [cx, cy] = cellOf(x0 + (x1 - x0) * n / steps, y0 + (y1 - y0) * n / steps); if (grid[cy]?.[cx] === "#") return false; }
    return true;
  };
  const scale = [1, 0.75, 1.25][variant % 3], extras = variant >= 3, wait = variant >= 6 ? (variant - 5) * 30 : 0;
  const reach = { blade: 70, blaster: 400, laser: 480, throwable: 220, spirit: 270 };
  let previousNext = false, previousPotion = false, lastEvent = "", stuck = 0, nudge = 0, previous = state;
  const horizon = 9000;
  for (let frame = 0; frame < horizon; frame++) {
    if (state.finished) return { passed: true, frames, events, final: state, ticks: frame };
    if (state.dead || state.lives < 3) return { passed: false, reason: "Player died", final: state, ticks: frame, trace };
    const x = state.x, y = state.y, distance = enemy => Math.hypot(enemy.x - x, enemy.y - y);
    const foes = state.enemies.filter(enemy => (enemy.kind !== "ghost" || state.weapons.includes("spirit")) && distance(enemy) < (enemy.kind === "ghost" ? 270 : 480) * scale
      && sees(x, y, enemy.x, enemy.y)).sort((a, b) => distance(a) - distance(b));
    const foe = foes[0];
    let want = state.weapon;
    if (foe) want = foe.kind === "ghost" ? "spirit" : ["laser", "blaster", ...(state.ammo > 0 && distance(foe) > 90 ? ["throwable"] : []), "blade"].find(name => state.weapons.includes(name));
    const next = want !== state.weapon && !previousNext;
    const input = { next, potion: state.hp <= 2 && state.potions > 0 && !previousPotion };
    // Some routes start late, so the monsters are elsewhere when the hero arrives.
    const waiting = frame < wait;
    if (!waiting && foe && distance(foe) < reach[want] * scale) {
      // Turn toward the monster in place and attack; the runtime's aim assist covers the last few degrees.
      const dx = foe.x - x, dy = foe.y - y, length = Math.hypot(dx, dy) || 1, ax = Math.abs(dx) > length * 0.38 ? Math.sign(dx) : 0, ay = Math.abs(dy) > length * 0.38 ? Math.sign(dy) : 0;
      Object.assign(input, { run: true, left: ax < 0, right: ax > 0, up: ay < 0, down: ay > 0, fire: !next && want === state.weapon });
    } else if (!waiting) {
      const chests = state.chests.filter(chest => !chest.opened && (chest.contents === "key" || chest.contents.startsWith("weapon:") || extras));
      const goal = chests.find(chest => chest.contents.startsWith("weapon:")) || chests.find(chest => chest.contents === "key") || chests[0]
        || (state.guardian && state.enemies.find(enemy => enemy.kind === "guardian")) || level.exit;
      const flow = field(cellOf(goal.x, goal.y)), [cx, cy] = cellOf(x, y);
      let step = flow.get(cy * columns + cx);
      // Knocked onto a trap or into a corner: step back to a neighbor on the route.
      if (!step) step = [[cx + 1, cy], [cx - 1, cy], [cx, cy + 1], [cx, cy - 1]].find(([nx, ny]) => flow.has(ny * columns + nx));
      const [tx, ty] = step ? [step[0] * 32 + 16, step[1] * 32 + 16] : [goal.x, goal.y];
      let dx = Math.abs(tx - x) > 3 ? Math.sign(tx - x) : 0, dy = Math.abs(ty - y) > 3 ? Math.sign(ty - y) : 0;
      const blocked = Math.hypot(x - previous.x, y - previous.y) < 0.2 && (dx || dy);
      stuck = blocked ? stuck + 1 : 0;
      if (stuck > 30) { nudge = 20; stuck = 0; }
      if (nudge > 0) { nudge--; [dx, dy] = dx ? [0, frame % 80 < 40 ? 1 : -1] : [frame % 80 < 40 ? 1 : -1, 0]; }
      Object.assign(input, { left: dx < 0, right: dx > 0, up: dy < 0, down: dy > 0 });
    }
    if (frame % 5 === 0) { trace.push([frame, Math.round(x), Math.round(y), state.hp, state.weapon, foe?.kind || ""]); if (trace.length > 20) trace.shift(); }
    const mask = Number(!!input.left) | Number(!!input.right) << 1 | Number(!!input.run) << 3 | Number(!!input.fire) << 4 | Number(!!input.next) << 5
      | Number(!!input.potion) << 6 | Number(!!input.up) << 7 | Number(!!input.down) << 8;
    if (frames.length && frames.at(-1)[0] === mask) frames.at(-1)[1]++; else frames.push([mask, 1]);
    previous = state;
    state = await api.step(input);
    previousNext = input.next; previousPotion = input.potion;
    const event = JSON.stringify([!!state.checkpoint, state.enemies.length, state.score, state.key, state.dead, state.finished]);
    if (event !== lastEvent) { events.push([frame, Math.round(state.x * 100) / 100, Math.round(state.y * 100) / 100, event]); lastEvent = event; }
  }
  return { passed: false, reason: "Controller exhausted 150 seconds of simulation", final: state, ticks: horizon };
}

async function replayRoute(index, checkpoint, frames) {
  const api = window.retroValidation;
  let state = await api.start(index, checkpoint);
  let ticks = 0;
  for (const [mask, count] of frames) {
    const input = { left: !!(mask & 1), right: !!(mask & 2), jump: !!(mask & 4), run: !!(mask & 8), fire: !!(mask & 16), next: !!(mask & 32), potion: !!(mask & 64),
      up: !!(mask & 128), down: !!(mask & 256), bomb: !!(mask & 512) };
    for (let n = 0; n < count; n++) {
      state = await api.step(input); ticks++;
      if (state.dead) return { passed: false, reason: "Recorded replay died", final: state, ticks };
    }
  }
  return { passed: !!state.finished, final: state, ticks };
}

async function validate(root, options = {}) {
  root = fs.realpathSync(path.resolve(root));
  const temporaryRoot = fs.realpathSync(os.tmpdir());
  const hash = contentHash(root), profile = fs.mkdtempSync(path.join(temporaryRoot, "retro-validation-"));
  const server = createServer(root);
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  let browser;
  let cancelled = false;
  const cancel = () => { cancelled = true; if (browser) { browser.cdp.close(); browser.child.kill(); } };
  const input = data => { if (String(data).trim() === "cancel") cancel(); };
  process.once("SIGINT", cancel); process.once("SIGTERM", cancel); process.stdin.on("data", input);
  const started = Date.now(), external = [], errors = [], results = [], replays = [];
  try {
    browser = await connectBrowser(browserPath(), profile);
    if (cancelled) throw new Error("Runtime validation cancelled.");
    const { cdp } = browser;
    await cdp.send("Page.enable"); await cdp.send("Runtime.enable");
    await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
    const version = await cdp.send("Browser.getVersion");
    cdp.on("Runtime.exceptionThrown", ({ exceptionDetails }) => errors.push(exceptionDetails.exception?.description || exceptionDetails.text));
    const origin = `http://127.0.0.1:${server.address().port}`;
    cdp.on("Fetch.requestPaused", ({ requestId, request }) => {
      if (request.url.startsWith(`${origin}/`) || request.url.startsWith("data:") || request.url.startsWith("blob:")) cdp.send("Fetch.continueRequest", { requestId }).catch(() => {});
      else { external.push(request.url); cdp.send("Fetch.failRequest", { requestId, errorReason: "BlockedByClient" }).catch(() => {}); }
    });
    await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
    await cdp.send("Page.navigate", { url: `${origin}/?validate=1` });
    let ready = false;
    for (let i = 0; i < 150; i++) {
      ready = await cdp.evaluate("Boolean(window.retroValidation?.levels?.length && window.retroGame.scene.isActive('Title'))");
      if (ready) break;
      if (errors.length) throw new Error(errors.join("\n"));
      await delay(100);
    }
    if (!ready) throw new Error("Runtime validation API did not become ready. Export the current runtime before validating.");
    const count = await cdp.evaluate("window.retroValidation.levels.length");
    const kind = await cdp.evaluate("(level => 'waves' in level ? 'shooter' : 'map' in level ? 'topdown' : 'route')(window.retroValidation.levels[0])");
    const attempt = { shooter: attemptShooter, topdown: attemptTopdown, route: attemptRoute }[kind];
    const total = Math.min(count, options.levels ?? count);
    for (let index = 0; index < total; index++) {
      for (const checkpoint of [false, true]) {
        let result;
        for (let variant = 0; variant < 9; variant++) {
          result = await cdp.evaluate(`(${attempt.toString()})(${index},${checkpoint},${variant})`, 120000);
          if (result.passed) {
            const replay = await cdp.evaluate(`(${replayRoute.toString()})(${index},${checkpoint},${JSON.stringify(result.frames)})`, 120000);
            if (!replay.passed) result = { ...replay, reason: "Successful controller route did not replay" };
            else { replays.push({ level: index, checkpoint, inputs: result.frames, events: result.events, ticks: result.ticks }); break; }
          }
        }
        const { frames, events, ...summary } = result;
        results.push({ level: index, checkpoint, ...summary });
        if (!result.passed) {
          await cdp.evaluate("(() => { const game = window.retroGame; game.renderer.preRender(); game.scene.render(game.renderer); game.renderer.postRender(); })()");
          const screenshot = await cdp.send("Page.captureScreenshot", { format: "png" });
          const directory = path.join(path.dirname(root), "validation-screenshots");
          fs.mkdirSync(directory, { recursive: true });
          fs.writeFileSync(path.join(directory, `level-${index + 1}-${checkpoint ? "checkpoint" : "spawn"}.png`), Buffer.from(screenshot.data, "base64"));
        }
        process.stdout.write(`Level ${index + 1}/${total} ${checkpoint ? "checkpoint" : "spawn"}: ${result.passed ? "PASS" : result.reason}\n`);
      }
    }
    const report = { version: 1, content_hash: hash, browser: version.product, user_agent: version.userAgent,
      timestep: 1 / 60, tested_levels: total, total_levels: count, external_requests: external, runtime_errors: errors,
      passed: results.every(result => result.passed) && total === count && !external.length && !errors.length,
      elapsed_seconds: (Date.now() - started) / 1000, results };
    fs.writeFileSync(path.join(root, "validation.json"), JSON.stringify(report, null, 2));
    fs.writeFileSync(path.join(root, "replays.json"), JSON.stringify({ version: 1, content_hash: hash, input_bits: ["left", "right", "jump", "run", "fire", "next", "potion", "up", "down", "bomb"], replays }, null, 2));
    return report;
  } finally {
    if (browser) { browser.cdp.close(); browser.child.kill(); }
    process.removeListener("SIGINT", cancel); process.removeListener("SIGTERM", cancel);
    process.stdin.removeListener("data", input); process.stdin.pause();
    await new Promise(resolve => server.close(resolve));
    // The profile is owned by this invocation, never a user's browser profile.
    for (let attempt = 0; attempt < 10; attempt++) {
      try {
        const resolved = fs.realpathSync(profile);
        if (path.dirname(resolved) !== temporaryRoot || !path.basename(resolved).startsWith("retro-validation-")) throw new Error("Validation profile escapes the temporary directory.");
        fs.rmSync(resolved, { recursive: true, force: true }); break;
      } catch (_) { await delay(100); }
    }
  }
}

if (require.main === module) {
  const root = process.argv[2], flag = process.argv.indexOf("--levels");
  if (!root) { process.stderr.write("Usage: node tools/validate_game.cjs <game-directory> [--levels count]\n"); process.exitCode = 2; }
  else validate(root, { levels: flag < 0 ? undefined : Number(process.argv[flag + 1]) }).then(report => {
    process.stdout.write(`${report.passed ? "PASS" : "FAIL"}: ${report.results.filter(value => value.passed).length}/${report.results.length} routes; ${report.elapsed_seconds.toFixed(1)}s\n`);
    if (!report.passed) process.exitCode = 1;
  }).catch(error => { process.stderr.write(`${error.stack}\n`); process.exitCode = 1; });
}

module.exports = { validate, contentHash, createServer, browserPath, connectBrowser };
