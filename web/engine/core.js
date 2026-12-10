/* Geekatplay Studio - Vladimir Chopine - geekatplay.com */
/* Retro game engine core: boot, menus, story, credits, results and saves. Each game type adds its own engine file after it. */
"use strict";

window.Retro = { engines: {} };

(async () => {
  const W = 960, H = 540, TILE = 32, STEP = 1000 / 60, BRAND = "Geekatplay Studio - Vladimir Chopine";
  const validating = new URLSearchParams(location.search).get("validate") === "1";
  const notice = document.getElementById("notice");
  function fail(message) {
    notice.hidden = false;
    notice.replaceChildren();
    const heading = document.createElement("h1"), detail = document.createElement("p");
    heading.textContent = "Unable to start the game"; detail.textContent = message;
    notice.append(heading, detail);
  }
  if (!window.Phaser) { fail("Restore vendor/phaser.min.js and serve this directory with a static HTTP server."); return; }
  // A double-clicked index.html cannot request game files, so the export bundles them into offline.js.
  if (location.protocol === "file:") {
    await new Promise(resolve => { const script = document.createElement("script"); script.src = "offline.js"; script.onload = script.onerror = resolve; document.head.append(script); });
    if (!window.RETRO_OFFLINE) { fail("offline.js is missing. Export the game again, or serve this directory with a static HTTP server (see SERVING.txt)."); return; }
  }
  const bundled = window.RETRO_OFFLINE?.files || {};
  const TILES = /^(tiles_w\d+|items)$/;

  // The run carries score, lives and collectibles between levels; each engine adds its own carried state (power-ups, inventory, craft).
  let spec, levels, storageKey, track = null, Engine = null;
  const run = { score: 0, lives: 3, coins: 0 };
  const save = { unlocked: 0, best: 0, volume: 0.5, reducedMotion: false, progress: null };
  function newRun() { Object.assign(run, { score: 0, lives: 3, coins: 0 }, Engine.fresh()); }
  function persist() {
    save.best = Math.max(save.best, run.score);
    if (validating) return;
    try { localStorage.setItem(storageKey, JSON.stringify(save)); } catch (_) { /* Browser storage may be disabled. */ }
  }
  function color(index, fallback) { return Phaser.Display.Color.HexStringToColor(spec.palette?.[index] || fallback).color; }
  function text(scene, x, y, value, size = 24, extra = {}) {
    return scene.add.text(x, y, String(value ?? ""), {
      fontFamily: "Retro, system-ui, sans-serif", fontSize: `${size}px`, color: "#f5f6ff",
      stroke: "#101626", strokeThickness: Math.max(3, size / 6), ...extra
    });
  }
  function cover(scene, key, alpha = 1) {
    if (!scene.textures.exists(key)) return null;
    const image = scene.add.image(W / 2, H / 2, key);
    return image.setScale(Math.max(W / image.width, H / image.height)).setAlpha(alpha);
  }
  // Storyteller faces come from portraits; a wobble makes them look like they are talking.
  function face(scene, key, x, y, scale) {
    if (!scene.textures.exists(key)) return null;
    const image = scene.add.image(x, y, key).setScale(scale);
    if (!save.reducedMotion) scene.tweens.add({ targets: image, angle: { from: -5, to: 5 }, scaleY: scale * 1.08, duration: 200, yoyo: true, repeat: -1, ease: "Sine.easeInOut" });
    return image;
  }
  function button(scene, x, y, label, action) {
    const box = scene.add.rectangle(x, y, 420, 46, color(2, "#6c4ce4"), 0.92).setStrokeStyle(2, 0xffffff, 0.55);
    const caption = text(scene, x, y, label, 21).setOrigin(0.5);
    if (caption.width > 396) caption.setFontSize(Math.max(12, 21 * 396 / caption.width));
    box.setInteractive({ useHandCursor: true }).on("pointerdown", action);
    return { box, caption, action };
  }
  function listen(scene, list, emitter, event, handler) {
    if (!emitter) return;
    emitter.on(event, handler); list.push([emitter, event, handler]);
  }
  // Keyboard, gamepad and pointer navigation for a vertical list of buttons. Returns a cleanup function.
  function menuKeys(scene, buttons, back) {
    let index = 0;
    const list = [], keyboard = scene.input.keyboard;
    const select = () => buttons.forEach((b, i) => b.box.setStrokeStyle(i === index ? 4 : 2, i === index ? 0xffde85 : 0xffffff, i === index ? 1 : 0.35));
    const move = step => { if (buttons.length) { index = (index + step + buttons.length) % buttons.length; select(); } };
    const choose = event => { if (!event?.repeat) buttons[index]?.action(); };
    select();
    listen(scene, list, keyboard, "keydown-UP", () => move(-1));
    listen(scene, list, keyboard, "keydown-DOWN", () => move(1));
    listen(scene, list, keyboard, "keydown-TAB", event => { event.preventDefault(); move(event.shiftKey ? -1 : 1); });
    listen(scene, list, keyboard, "keydown-ENTER", choose);
    listen(scene, list, keyboard, "keydown-SPACE", choose);
    if (back) listen(scene, list, keyboard, "keydown-ESC", back);
    listen(scene, list, scene.input.gamepad, "down", (_, pad) => {
      if (pad.index === 12) move(-1); else if (pad.index === 13) move(1);
      else if (pad.index === 0 || pad.index === 9) choose(); else if (pad.index === 1 && back) back();
    });
    buttons.forEach((b, i) => b.box.on("pointerover", () => { index = i; select(); }));
    const cleanup = () => list.splice(0).forEach(([emitter, event, handler]) => emitter.off(event, handler));
    scene.events.once("shutdown", cleanup);
    return cleanup;
  }
  function playAnimation(sprite, state) {
    const key = `${sprite.texture.key}-${state}`;
    if (sprite.scene.anims.exists(key)) sprite.play(key, true);
  }
  function sound(scene, key, volume = 1) { if (!validating && scene.cache.audio.exists(key)) scene.sound.play(key, { volume: save.volume * volume }); }
  // Each screen names its track (title, w0.., guardian, ending); games without generated music loop one melody.
  function music(scene, name) {
    if (validating) return;
    const key = scene.cache.audio.exists(`music_${name}`) ? `music_${name}` : "music";
    if (!scene.cache.audio.exists(key) || track?.key === key) return;
    track?.destroy(); track = scene.sound.add(key, { loop: true, volume: save.volume * 0.35 }); track.play();
  }
  function worldStory(index, then) {
    const level = levels[index], world = level.world;
    const pages = [world.story, `${world.guardian.name} awaits at the end of this world.`];
    return { scene: "Story", data: { image: `story_w${level.wi}`, heading: `World ${level.wi + 1} · ${world.name}`, pages, faces: [null, `face_guardian_w${level.wi}`], then, music: `w${level.wi}` } };
  }
  function startLevel(scene, index, fresh = false, resume = false) {
    if (fresh) newRun();
    if (resume && save.progress) {
      newRun();
      for (const key of Object.keys(run)) if (key in save.progress) run[key] = structuredClone(save.progress[key]);
    }
    let next = { scene: Engine.key, data: { index, checkpoint: resume && save.progress?.checkpoint } };
    if (levels[index].li === 0 && !resume) next = worldStory(index, next);
    if (fresh && index === 0) next = { scene: "Story", data: { image: "story_intro", heading: spec.title, pages: spec.story.intro, then: next } };
    scene.scene.start(next.scene, next.data);
  }

  // Every engine's level scene builds on Stage: the level card, storyteller lines, banners, pause, progress and level completion.
  class Stage extends Phaser.Scene {
    static guardianHint = "guards the exit";
    constructor() { super(new.target.key); }
    init(data) {
      this.index = data.index; this.startCheckpoint = !!data.checkpoint; this.checkpoint = null;
      this.dead = false; this.finished = false; this.paused = false; this.invulnerable = 0; this.elapsed = 0; this.taunted = false;
      this.background = null; this.hud = null; this.message = null; this.speech = null; this.intro = null; this.validationInput = {}; this.touch = {};
    }
    showHud() {}
    showIntro() {
      this.physics.pause();
      const { world, wi, li, name, intro } = this.level;
      const shade = this.add.rectangle(W / 2, H / 2, W, H, 0x060b18, 0.92).setScrollFactor(0).setDepth(30);
      const label = text(this, W / 2, 110, `WORLD ${wi + 1}-${li + 1}\n${name}\n\n${intro}`, 26, { align: "center", wordWrap: { width: 800 }, lineSpacing: 10 }).setOrigin(0.5, 0).setScrollFactor(0).setDepth(31);
      const hero = this.add.sprite(W / 2 - 40, 400, "hero").setScale(1.5).setScrollFactor(0).setDepth(31);
      const count = text(this, W / 2 + 10, 400, `x ${run.lives}`, 28).setOrigin(0, 0.5).setScrollFactor(0).setDepth(31);
      const hint = text(this, W / 2, 470, this.level.guardian ? `${world.guardian.name} ${this.constructor.guardianHint}!` : "Enter, A or tap to start", 18).setOrigin(0.5).setScrollFactor(0).setDepth(31);
      playAnimation(hero, "idle");
      shade.setInteractive().once("pointerdown", () => this.closeIntro());
      this.intro = [shade, label, hero, count, hint];
      this.introTimer = this.time.delayedCall(2600, () => this.closeIntro());
    }
    closeIntro() {
      if (!this.intro) return;
      this.intro.forEach(obj => obj.destroy()); this.intro = null; this.introTimer?.remove(); this.physics.resume();
      if (this.textures.exists("face_hero")) this.say("face_hero", this.level.intro, 3600);
    }
    // A storyteller face speaks from the top right; games without portrait faces show the plain banner.
    say(key, message, duration = 3200) {
      this.speech?.forEach(part => part.destroy()); this.speech = null;
      if (!this.textures.exists(key)) { this.toast(message, duration); return; }
      const parts = this.speech = [this.add.rectangle(W - 16, 60, 540, 112, 0x101626, 0.9).setOrigin(1, 0).setStrokeStyle(2, 0xffffff, 0.5),
        face(this, key, W - 500, 116, 1), text(this, W - 440, 70, message, 18, { wordWrap: { width: 410 }, lineSpacing: 4 })];
      parts.forEach(part => part.setScrollFactor(0).setDepth(26));
      this.time.delayedCall(duration, () => { if (this.speech === parts) { parts.forEach(part => part.destroy()); this.speech = null; } });
    }
    toast(message, duration = 2000) {
      this.message?.destroy();
      const label = this.message = text(this, W / 2, 70, message, 20, { align: "center", backgroundColor: "#101626ee", padding: { x: 18, y: 10 }, wordWrap: { width: 820 } }).setOrigin(0.5, 0).setScrollFactor(0).setDepth(25);
      this.time.delayedCall(duration, () => label.destroy());
    }
    collect() {
      run.score += 100; run.coins++;
      if (run.coins % 100 === 0) { run.lives++; sound(this, "life"); this.toast("Extra life!"); } else sound(this, "coin", 0.7);
      this.showHud();
    }
    recordProgress() { save.progress = { index: this.index, checkpoint: !!this.checkpoint, ...structuredClone(run) }; persist(); }
    togglePause() {
      if (this.dead || this.finished || this.intro) return;
      this.paused = !this.paused;
      if (this.paused) {
        this.recordProgress(); this.physics.pause(); this.anims.pauseAll(); this.time.paused = true;
        this.pauseShade = this.add.rectangle(W / 2, H / 2, W, H, 0x060b18, 0.88).setScrollFactor(0).setDepth(50).setInteractive();
        this.pauseShade.on("pointerdown", () => this.togglePause());
        this.pauseText = text(this, W / 2, H / 2, `${spec.copy.pause}\n\nEsc, P or Start resume · M ${spec.copy.title}`, 28, { align: "center", wordWrap: { width: 860 } }).setOrigin(0.5).setScrollFactor(0).setDepth(51);
        this.input.keyboard.once("keydown-M", () => { if (this.paused) this.scene.start("Title"); });
      } else { this.physics.resume(); this.anims.resumeAll(); this.time.paused = false; this.pauseShade.destroy(); this.pauseText.destroy(); this.input.keyboard.removeAllListeners("keydown-M"); }
    }
    // After a lost life: true when no lives are left and the result screen takes over.
    gameOver() {
      if (run.lives > 0) return false;
      save.progress = null; persist();
      if (!validating) this.scene.start("Result", { index: this.index, lost: true });
      return true;
    }
    // The level is cleared: bank the bonus, unlock the next level and carry the run into it.
    complete() {
      this.finished = true; run.score += 1000; sound(this, "victory");
      save.unlocked = Math.max(save.unlocked, Math.min(levels.length - 1, this.index + 1));
      save.progress = this.index < levels.length - 1 ? { index: this.index + 1, checkpoint: false, ...structuredClone(run) } : null; persist();
      if (!validating) this.time.delayedCall(900, () => this.scene.start("Result", { index: this.index, lost: false }));
    }
  }

  class Boot extends Phaser.Scene {
    constructor() { super("Boot"); }
    preload() {
      const ready = window.RETRO_PREVIEW_SPEC || window.RETRO_OFFLINE?.game;
      if (ready) this.cache.json.add("game", ready);
      else this.load.json("game", "game.json");
      this.load.on("loaderror", file => { this.failed = true; fail(`Could not load ${file.src}. Keep exported files together and use a static HTTP server.`); });
    }
    create() {
      if (this.failed) return;
      spec = this.cache.json.get("game");
      if (!spec?.worlds?.length) { fail("game.json has no campaign worlds."); return; }
      const engine = Retro.engines[spec.genre || "platformer"];
      if (!engine) { fail(`This game needs the ${spec.genre} engine, which runtime.js does not contain. Export the game again.`); return; }
      levels = spec.worlds.flatMap((world, wi) => world.levels.map((level, li) => ({ ...level, world, wi, li })));
      if (!levels.length) { fail("The campaign contains no levels."); return; }
      document.title = spec.title;
      storageKey = `retro:${spec.id || spec.title}`;
      try {
        const stored = JSON.parse(localStorage.getItem(storageKey));
        if (stored && !validating) Object.assign(save, stored, { unlocked: Math.min(levels.length - 1, Math.max(0, stored.unlocked | 0)), best: Math.max(0, stored.best | 0), volume: Math.min(1, Math.max(0, Number(stored.volume ?? 0.5))) });
      } catch (_) { /* Fresh progress when browser storage is unavailable. */ }
      Engine = engine({ W, H, TILE, spec, levels, save, run, validating, color, text, face, sound, music, playAnimation, Stage });
      this.scene.add(Engine.key, Engine);
      newRun();
      const assets = spec.assets || {};
      for (const key of ["hero", "items"]) if (!assets[key]) { fail(`The generated ${key} artwork is missing.`); return; }
      for (const [key, path] of Object.entries(assets)) {
        if (spec.animation?.[key]) this.load.spritesheet(key, bundled[path] || path, { frameWidth: 64, frameHeight: 64 });
        else if (TILES.test(key)) this.load.spritesheet(key, bundled[path] || path, { frameWidth: 32, frameHeight: 32 });
        else this.load.image(key, bundled[path] || path);
      }
      for (const [key, path] of Object.entries(spec.audio || {})) this.load.audio(key, bundled[path] || path);
      this.load.once("complete", () => {
        for (const key of Object.keys(spec.animation || {})) {
          for (const [state, data] of Object.entries(spec.animation[key].states))
            this.anims.create({ key: `${key}-${state}`, frames: data.frames.map(frame => ({ key, frame })), frameRate: data.fps, repeat: data.repeat });
        }
        this.anims.create({ key: "coin-spin", frames: [0, 1, 2, 3].map(frame => ({ key: "items", frame })), frameRate: 8, repeat: -1 });
        notice.hidden = true;
        this.scene.start("Title");
      });
      this.load.start();
    }
  }

  class Title extends Phaser.Scene {
    constructor() { super("Title"); }
    create() {
      this.cameras.main.setBackgroundColor(color(0, "#16213a"));
      cover(this, "splash");
      music(this, "title");
      this.add.rectangle(W / 2, H / 2, W, H, 0x070b18, 0.35);
      this.add.rectangle(W / 2, 64, W, 128, 0x070b18, 0.55);
      const title = text(this, W / 2, 22, spec.title, 46, { wordWrap: { width: 880 }, align: "center", color: "#ffe9a8" }).setOrigin(0.5, 0);
      if (title.height > 90) title.setFontSize(Math.max(20, 46 * 90 / title.height));
      text(this, W / 2, 112, spec.premise, 17, { wordWrap: { width: 820 }, align: "center" }).setOrigin(0.5, 0.5);
      if (spec.status !== "ready") text(this, W - 12, H - 22, "DRAFT · see validation.json", 13).setOrigin(1, 0);
      playAnimation(this.add.sprite(120, 400, "hero").setScale(2.5), "run");
      const buttons = [button(this, W / 2, 200, spec.copy.start, () => startLevel(this, 0, true))];
      if (save.progress && save.progress.lives > 0) buttons.push(button(this, W / 2, 254, "Continue", () => startLevel(this, Math.min(save.unlocked, save.progress.index), false, true)));
      const y = 200 + buttons.length * 54;
      buttons.push(button(this, W / 2, y, spec.copy.select, () => this.scene.start("Select")));
      buttons.push(button(this, W / 2, y + 54, "Settings & controls", () => this.scene.start("Settings")));
      menuKeys(this, buttons);
      text(this, W / 2, H - 56, `Best ${save.best} · ${levels.length} levels in ${spec.worlds.length} worlds`, 16).setOrigin(0.5);
      text(this, W / 2, H - 26, BRAND, 13, { color: "#cfd6ff" }).setOrigin(0.5);
    }
  }

  class Settings extends Phaser.Scene {
    constructor() { super("Settings"); }
    create() {
      this.cameras.main.setBackgroundColor(color(0, "#16213a"));
      text(this, W / 2, 40, "Settings & controls", 34).setOrigin(0.5);
      const volume = button(this, W / 2, 110, "", () => { save.volume = Math.round(((save.volume + 0.25) % 1.25) * 100) / 100; update(); persist(); track?.setVolume(save.volume * 0.35); sound(this, "coin"); });
      const motion = button(this, W / 2, 164, "", () => { save.reducedMotion = !save.reducedMotion; update(); persist(); });
      const update = () => { volume.caption.setText(`Sound volume: ${Math.round(save.volume * 100)}%`); motion.caption.setText(`Reduced motion: ${save.reducedMotion ? "On" : "Off"}`); };
      update();
      const info = text(this, W / 2, 205, [
        ...Engine.controls(spec),
        `Collect 100 ${spec.items.collectible.name} for an extra life.`,
        "", `Starring ${spec.hero.name} · ${BRAND}`,
        "Phaser 3.90.0 (MIT) · DejaVu Sans · original synthesized audio",
        "Artwork and writing made with local models; see CREDITS.txt"
      ].join("\n"), 16, { align: "center", wordWrap: { width: 900 }, lineSpacing: 7 }).setOrigin(0.5, 0);
      // Long control lists shrink to stay above the button.
      if (info.height > 240) info.setFontSize(Math.max(11, Math.floor(16 * 240 / info.height)));
      menuKeys(this, [volume, motion, button(this, W / 2, 478, spec.copy.title, () => this.scene.start("Title"))], () => this.scene.start("Title"));
    }
  }

  class Select extends Phaser.Scene {
    constructor() { super("Select"); }
    create() {
      this.cameras.main.setBackgroundColor(color(0, "#16213a"));
      const pages = Math.ceil(levels.length / 6);
      let page = Math.floor(save.unlocked / 6), cleanup = null;
      const objects = [];
      const turn = step => { page = Math.min(pages - 1, Math.max(0, page + step)); draw(); };
      const draw = () => {
        cleanup?.(); objects.forEach(obj => obj?.destroy()); objects.length = 0;
        const world = levels[page * 6].world;
        objects.push(cover(this, `background_w${levels[page * 6].wi}`, 0.45), text(this, W / 2, 34, world.name, 32).setOrigin(0.5));
        const options = [];
        for (let n = 0; n < 6 && page * 6 + n < levels.length; n++) {
          const i = page * 6 + n, level = levels[i], locked = i > save.unlocked;
          const b = button(this, W / 2, 104 + n * 54, `${level.wi + 1}-${level.li + 1}  ${level.name}${locked ? " · locked" : ""}`, () => { if (!locked) startLevel(this, i, true); });
          b.box.setAlpha(locked ? 0.35 : 1);
          objects.push(b.box, b.caption);
          if (!locked) options.push(b);
        }
        cleanup = menuKeys(this, options, () => this.scene.start("Title"));
        objects.push(text(this, W / 2, 470, `Page ${page + 1}/${pages} · ← → pages · Esc back`, 18).setOrigin(0.5));
      };
      draw();
      this.input.keyboard.on("keydown-LEFT", () => turn(-1));
      this.input.keyboard.on("keydown-RIGHT", () => turn(1));
      const pads = this.input.gamepad, pad = (_, b) => { if (b.index === 14) turn(-1); else if (b.index === 15) turn(1); };
      pads?.on("down", pad);
      this.events.once("shutdown", () => { pads?.off("down", pad); this.input.keyboard.removeAllListeners(); });
    }
  }

  class Story extends Phaser.Scene {
    constructor() { super("Story"); }
    init(data) { this.story = data; this.page = 0; }
    create() {
      const { image, heading, pages, then, faces = [] } = this.story;
      music(this, this.story.music || "title");
      this.cameras.main.setBackgroundColor(color(0, "#16213a"));
      cover(this, image);
      this.add.rectangle(W / 2, H - 92, W, 184, 0x070b18, 0.82);
      text(this, 24, 18, heading, 26, { color: "#ffe9a8" });
      const body = text(this, 40, H - 168, "", 23, { wordWrap: { width: W - 80 }, lineSpacing: 6 });
      const footer = text(this, W - 24, H - 30, "", 15).setOrigin(1, 0.5);
      let speaker = null;
      const show = () => {
        // A page's own face speaks it (a guardian announcing itself); otherwise the hero's face narrates.
        speaker?.destroy();
        const key = [faces[this.page], "face_hero"].find(key => key && this.textures.exists(key));
        speaker = key ? face(this, key, 104, H - 96, 1.7) : null;
        body.setX(speaker ? 206 : 40).setWordWrapWidth(speaker ? W - 246 : W - 80);
        body.setText(pages[this.page]); footer.setText(`${this.page + 1}/${pages.length} · Enter, Space or A continue · Esc skip`);
      };
      let done = false;
      const finish = () => { if (!done) { done = true; this.scene.start(then.scene, then.data); } };
      const advance = event => { if (event?.repeat) return; if (++this.page >= pages.length) finish(); else show(); };
      show();
      this.input.keyboard.on("keydown-ENTER", advance); this.input.keyboard.on("keydown-SPACE", advance);
      this.input.keyboard.on("keydown-ESC", finish); this.input.on("pointerdown", advance);
      const pads = this.input.gamepad, pad = (_, b) => { if (b.index === 0) advance(); else if (b.index === 9 || b.index === 1) finish(); };
      pads?.on("down", pad);
      this.events.once("shutdown", () => { pads?.off("down", pad); this.input.keyboard.removeAllListeners(); this.input.off("pointerdown", advance); });
    }
  }

  class Credits extends Phaser.Scene {
    constructor() { super("Credits"); }
    create() {
      this.cameras.main.setBackgroundColor(color(0, "#16213a"));
      cover(this, "story_ending", 0.35);
      music(this, "ending");
      const lines = [spec.title, "", `Starring ${spec.hero.name}`, "",
        ...spec.worlds.map((world, i) => `World ${i + 1} · ${world.name} — ${world.guardian.name}`), "",
        `Final score ${run.score} · Best ${save.best}`, "", "Thank you for playing!", "",
        BRAND, "geekatplay.com", "Built with Phaser 3.90.0 (MIT) and DejaVu Sans",
        "Artwork and writing made with local models", "Original synthesized music and sound"];
      const roll = text(this, W / 2, H + 20, lines.join("\n"), 22, { align: "center", lineSpacing: 8 }).setOrigin(0.5, 0);
      const leave = () => this.scene.start("Title");
      this.tweens.add({ targets: roll, y: Math.min(60, H - roll.height - 40), duration: save.reducedMotion ? 1 : 9000, onComplete: () => text(this, W / 2, H - 26, "Enter or A to return", 16).setOrigin(0.5) });
      this.input.keyboard.on("keydown-ENTER", leave); this.input.keyboard.on("keydown-ESC", leave); this.input.on("pointerdown", leave);
      const pads = this.input.gamepad, pad = (_, b) => { if (b.index === 0 || b.index === 9) leave(); };
      pads?.on("down", pad);
      this.events.once("shutdown", () => { pads?.off("down", pad); this.input.keyboard.removeAllListeners(); this.input.off("pointerdown", leave); });
    }
  }

  class Result extends Phaser.Scene {
    constructor() { super("Result"); }
    init(data) { this.result = data; }
    create() {
      const { index, lost } = this.result, complete = !lost && index === levels.length - 1, level = levels[index];
      const worldDone = !lost && !complete && level.guardian;
      this.cameras.main.setBackgroundColor(color(0, "#16213a"));
      cover(this, `background_w${level.wi}`, 0.4);
      playAnimation(this.add.sprite(W / 2, 110, "hero").setScale(2.2), lost ? "defeat" : "idle");
      const heading = lost ? spec.copy.game_over : complete ? "Adventure complete!" : worldDone ? `${level.world.name} cleared!` : spec.copy.victory;
      text(this, W / 2, 200, heading, 38, { color: "#ffe9a8", align: "center", wordWrap: { width: 880 } }).setOrigin(0.5);
      text(this, W / 2, 252, `${level.wi + 1}-${level.li + 1} ${level.name}\nScore ${run.score} · ${spec.items.collectible.name} ${run.coins} · Best ${save.best}`, 20, { align: "center", wordWrap: { width: 820 }, lineSpacing: 6 }).setOrigin(0.5, 0);
      const buttons = [];
      if (complete) buttons.push(button(this, W / 2, 380, "Continue", () => this.scene.start("Story", { image: "story_ending", heading: spec.title, pages: spec.story.ending, then: { scene: "Credits" }, music: "ending" })));
      else buttons.push(button(this, W / 2, 380, lost ? spec.copy.retry : spec.copy.next, () => { if (lost) newRun(); startLevel(this, lost ? index : index + 1); }));
      buttons.push(button(this, W / 2, 436, spec.copy.title, () => this.scene.start("Title")));
      menuKeys(this, buttons);
    }
  }

  if (document.fonts) { await document.fonts.load("20px Retro"); await document.fonts.ready; }
  const game = new Phaser.Game({ type: Phaser.AUTO, parent: "game", width: W, height: H, pixelArt: true,
    scale: { mode: Phaser.Scale.FIT, autoCenter: Phaser.Scale.CENTER_BOTH },
    input: { gamepad: true, activePointers: 4 },
    physics: { default: "arcade", arcade: { gravity: { y: 1400 }, fixedStep: true, fps: 60 } },
    scene: [Boot, Title, Settings, Select, Story, Credits, Result], backgroundColor: "#080d19" });
  if (validating) {
    window.retroGame = game;
    let tick = 0;
    const snapshot = () => {
      const scene = game.scene.getScene(Engine.key);
      return scene.hero ? { ready: true, ...scene.snapshot() } : { ready: false };
    };
    window.retroValidation = {
      get levels() { return game.scene.isActive("Boot") ? undefined : levels; },
      start(index, checkpoint = false) {
        if (!levels || !Engine || !game.scene.isActive("Title") && !game.scene.isActive(Engine.key) && !game.scene.isActive("Result")) throw new Error("Game assets are still loading.");
        if (!Number.isInteger(index) || index < 0 || index >= levels.length) throw new Error("Invalid level index.");
        game.loop.sleep(); newRun();
        for (const key of ["Title", "Result", "Select", "Settings", "Story", "Credits", Engine.key]) game.scene.stop(key);
        game.scene.start(Engine.key, { index, checkpoint });
        game.headlessStep(tick += STEP, STEP);
        return snapshot();
      },
      step(input = {}) {
        const scene = game.scene.getScene(Engine.key); scene.validationInput = input;
        game.headlessStep(tick += STEP, STEP);
        return snapshot();
      },
      snapshot
    };
  }
})();
