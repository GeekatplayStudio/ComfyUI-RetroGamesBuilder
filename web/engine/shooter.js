/* Geekatplay Studio - Vladimir Chopine - geekatplay.com */
/* Vertical shooter engine: the craft flies up a scrolling playfield between two side panels that hold the HUD and the storyteller. */
"use strict";

Retro.engines.shooter = ({ W, H, spec, levels, save, run, validating, color, text, face, sound, music, Stage }) => {
  const FIELD = { left: 192, right: 768 }, HERO_R = 6, BULLET_R = 5, SHOT_SPEED = 640;
  // Shot offsets (pixels) and angles (radians) per power level; level 4 also fires faster.
  const VOLLEYS = [[[0, 0]], [[-8, 0], [8, 0]], [[-10, -0.12], [0, 0], [10, 0.12]],
    [[-12, -0.24], [-6, -0.12], [0, 0], [6, 0.12], [12, 0.24]], [[-12, -0.24], [-6, -0.12], [0, 0], [6, 0.12], [12, 0.24]]];
  const CRAFT = { fighter: { hp: 1, r: 16, score: 100, medals: 1 }, gunship: { hp: 14, r: 30, score: 500, medals: 3 }, turret: { hp: 5, r: 18, score: 300, medals: 1 } };
  const clamp = Phaser.Math.Clamp;

  return class Shooter extends Stage {
    static key = "Shooter";
    static guardianHint = "awaits at the end of the stage";
    // The craft's power level (0-4) grows it, options fly beside it and bombs clear the screen.
    static fresh() { return { ship: { power: 0, options: 0, bombs: 2 } }; }
    static controls(spec) {
      return ["Keyboard: arrows or W A S D fly · hold Space or Z to fire · X bomb · Shift slow, precise flying · Esc or P pause",
        "Gamepad: stick or D-pad fly · A fire · B bomb · X or RB slow · Start pause",
        "Touch: drag anywhere to fly and fire · B bomb",
        `${spec.items.power.name} powers up and grows your craft, ${spec.items.option.name} adds a helper, ${spec.items.bomb.name} adds a bomb and ${spec.items.shield.name} blocks one hit.`];
    }
    init(data) {
      super.init(data);
      this.distance = 0; this.enemies = []; this.bullets = []; this.shots = []; this.items = []; this.drones = [];
      this.boss = null; this.shield = false; this.nextShot = 0; this.previousBomb = false; this.finishAt = 0; this.spawned = 0;
    }
    create() {
      this.anims.resumeAll(); this.time.paused = false;
      const level = this.level = levels[this.index], wi = level.wi, width = FIELD.right - FIELD.left;
      this.cameras.main.setBackgroundColor(level.world.background || color(0, "#16213a"));
      music(this, `w${wi}`);
      if (!this.textures.exists("orb")) {
        const draw = this.make.graphics({ add: false });
        draw.fillStyle(color(4, "#ff5a8a")).fillCircle(7, 7, 7).fillStyle(0xffffff).fillCircle(7, 7, 3.5).generateTexture("orb", 14, 14).clear();
        draw.fillStyle(0xffffff).fillRect(0, 0, 4, 4).generateTexture("spark", 4, 4).clear();
        draw.fillStyle(0xff8a2a).fillEllipse(6, 10, 12, 20).fillStyle(0xfff2a0).fillEllipse(6, 7, 6, 12).generateTexture("flame", 12, 20).destroy();
      }
      const backdrop = `background_w${wi}`;
      if (this.textures.exists(backdrop)) {
        const source = this.textures.get(backdrop).getSourceImage();
        this.background = this.add.tileSprite(W / 2, H / 2, width, H, backdrop).setTileScale(width / source.width);
      }
      this.distance = this.startCheckpoint ? level.checkpoint : 0; this.checkpoint = this.startCheckpoint;
      this.waves = level.waves.filter(wave => wave.at > this.distance);
      this.pending = [...level.powerups, ...level.medals.flatMap(group => Array.from({ length: group.count }, (_, n) => ({ at: group.at + n * 40, x: group.x, kind: "medal" })))]
        .filter(item => item.at > this.distance).sort((a, b) => a.at - b.at);
      this.flame = this.add.image(W / 2, H - 50, "flame").setDepth(4).setBlendMode(Phaser.BlendModes.ADD);
      this.hero = this.add.image(W / 2, H - 80, "hero").setDepth(5);
      this.core = this.add.circle(0, 0, HERO_R, 0xffffff).setStrokeStyle(2, 0xff3a6a).setDepth(7).setVisible(false);
      this.shieldRing = this.add.circle(0, 0, 40).setStrokeStyle(3, 0x8fe3ff, 0.9).setDepth(6).setVisible(false);
      this.sparks = this.add.particles(0, 0, "spark", { speed: { min: 40, max: 260 }, lifespan: 520, scale: { start: 2.2, end: 0 },
        tint: [0xffffff, 0xffd84a, 0xff7a3a], emitting: false }).setDepth(8);
      // Side panels: score and craft status on the left, the storyteller on the right.
      for (const x of [FIELD.left / 2, (FIELD.right + W) / 2]) this.add.rectangle(x, H / 2, FIELD.left, H, 0x0b1122, 0.94).setStrokeStyle(2, color(2, "#6c4ce4"), 0.8).setDepth(20);
      this.hud = text(this, 14, 14, "", 17, { wordWrap: { width: FIELD.left - 24 }, lineSpacing: 6 }).setDepth(21);
      text(this, 14, H - 66, "STAGE", 14).setDepth(21);
      this.add.rectangle(14, H - 40, FIELD.left - 28, 10, 0xffffff, 0.2).setOrigin(0, 0.5).setDepth(21);
      this.progress = this.add.rectangle(14, H - 40, FIELD.left - 28, 10, color(3, "#f2c14e")).setOrigin(0, 0.5).setDepth(22);
      this.speaker = null;
      this.line = text(this, FIELD.right + 12, 250, spec.hero.name, 16, { wordWrap: { width: W - FIELD.right - 24 }, lineSpacing: 4 }).setDepth(21);
      this.speak("face_hero", 0);
      this.bossBar = this.add.rectangle(FIELD.left + 20, 14, width - 40, 8, 0xff4a5a).setOrigin(0, 0.5).setDepth(22).setVisible(false);
      this.applyShip();
      this.keys = this.input.keyboard.addKeys("LEFT,RIGHT,UP,DOWN,W,A,S,D,SPACE,Z,X,SHIFT,P,ESC,ENTER");
      this.input.keyboard.addCapture(["SPACE", "UP", "DOWN", "LEFT", "RIGHT"]);
      this.input.keyboard.on("keydown-ESC", () => this.intro ? this.closeIntro() : this.togglePause());
      this.input.keyboard.on("keydown-P", () => this.togglePause());
      this.input.keyboard.on("keydown-ENTER", () => this.closeIntro());
      const pads = this.input.gamepad, pad = (_, b) => { if (b.index === 9) this.intro ? this.closeIntro() : this.togglePause(); else if (b.index === 0) this.closeIntro(); };
      pads?.on("down", pad);
      if (!validating && this.sys.game.device.input.touch) this.touchControls();
      this.recordProgress();
      if (!validating) this.showIntro();
      this.events.once("shutdown", () => { pads?.off("down", pad); this.input.keyboard.removeAllListeners(); this.input.removeAllListeners(); this.time.paused = false; });
    }
    // Drag anywhere in the playfield to fly and fire; the B button launches a bomb.
    touchControls() {
      const field = this.add.zone(W / 2, H / 2, FIELD.right - FIELD.left, H).setInteractive();
      let last = null;
      field.on("pointerdown", pointer => { last = { x: pointer.x, y: pointer.y }; this.touch.fire = true; this.closeIntro(); });
      this.input.on("pointermove", pointer => {
        if (!last || !pointer.isDown) return;
        // Drags while destroyed or paused would pile up and jump the craft when it flies again.
        if (!this.dead && !this.paused) { this.touch.dx = (this.touch.dx || 0) + pointer.x - last.x; this.touch.dy = (this.touch.dy || 0) + pointer.y - last.y; }
        last = { x: pointer.x, y: pointer.y };
      });
      this.input.on("pointerup", () => { last = null; this.touch.fire = false; });
      const bomb = this.add.circle(FIELD.left / 2, H - 120, 40, 0xffffff, 0.16).setStrokeStyle(3, 0xffffff, 0.45).setDepth(40).setInteractive();
      text(this, FIELD.left / 2, H - 120, "B", 26).setOrigin(0.5).setDepth(41);
      bomb.on("pointerdown", () => { this.touch.bomb = true; }); bomb.on("pointerup", () => { this.touch.bomb = false; }); bomb.on("pointerout", () => { this.touch.bomb = false; });
      const pause = this.add.circle(W - 34, 34, 22, 0xffffff, 0.16).setDepth(40).setInteractive();
      text(this, W - 34, 34, "II", 18).setOrigin(0.5).setDepth(41);
      pause.on("pointerdown", () => this.togglePause());
    }
    readInput() {
      if (validating) return this.validationInput;
      const keys = this.keys, pad = this.input.gamepad?.pad1, sx = pad ? pad.leftStick.x : 0, sy = pad ? pad.leftStick.y : 0, touch = this.touch;
      return {
        left: keys.LEFT.isDown || keys.A.isDown || !!pad?.left || sx < -0.4, right: keys.RIGHT.isDown || keys.D.isDown || !!pad?.right || sx > 0.4,
        up: keys.UP.isDown || keys.W.isDown || !!pad?.up || sy < -0.4, down: keys.DOWN.isDown || keys.S.isDown || !!pad?.down || sy > 0.4,
        fire: keys.SPACE.isDown || keys.Z.isDown || !!pad?.A || (pad?.R2 || 0) > 0.5 || !!touch.fire,
        bomb: keys.X.isDown || !!pad?.B || !!touch.bomb, run: keys.SHIFT.isDown || !!pad?.X || (pad?.R1 || 0) > 0.5
      };
    }
    // The craft's look follows its power: the upgrade art at levels 2 and 4, a little bigger at every level.
    applyShip() {
      const ship = run.ship;
      const key = ship.power >= 4 && this.textures.exists("hero_3") ? "hero_3" : ship.power >= 2 && this.textures.exists("hero_2") ? "hero_2" : "hero";
      const grew = this.hero.texture.key !== key;
      this.hero.setTexture(key); this.shipScale = 1 + ship.power * 0.07; this.hero.setScale(this.shipScale);
      if (grew && !save.reducedMotion) this.tweens.add({ targets: this.hero, scale: this.shipScale * 1.35, duration: 120, yoyo: true });
      while (this.drones.length > ship.options) this.drones.pop().destroy();
      while (this.drones.length < ship.options) this.drones.push(this.add.image(this.hero.x, this.hero.y, "items", spec.item_frames.option).setDepth(5).setScale(1.2));
      this.showHud();
    }
    showHud() {
      if (!this.hud) return;
      const { wi, li } = this.level, ship = run.ship;
      this.hud.setText([spec.hero.name, "", `SCORE ${run.score}`, `BEST ${Math.max(save.best, run.score)}`, "", `WORLD ${wi + 1}-${li + 1}`, `LIVES ${run.lives}`,
        `BOMBS ${"●".repeat(ship.bombs) || "-"}`, `POWER ${"■".repeat(ship.power)}${"□".repeat(4 - ship.power)}`, `${spec.items.collectible.name} x${run.coins}`,
        ...(this.shield ? [spec.items.shield.name] : [])].join("\n"));
    }
    // The storyteller speaks from the right panel: a portrait face wobbles while talking; without one the craft or guardian is shown.
    say(key, message, duration = 3200) {
      this.line.setText(message);
      this.speak(key, duration);
    }
    speak(key, duration) {
      const portrait = this.textures.exists(key), image = portrait ? key : key.replace(/^face_/, "");
      if (!this.textures.exists(image)) return;
      const source = this.textures.get(image).getSourceImage(), scale = portrait ? 1.6 : 140 / Math.max(source.width, source.height), x = (FIELD.right + W) / 2;
      this.speaker?.destroy();
      const speaker = this.speaker = (portrait && duration ? face(this, image, x, 150, scale) : this.add.image(x, 150, image).setScale(scale)).setDepth(21);
      if (portrait && duration) this.time.delayedCall(duration, () => { if (speaker.active) { this.tweens.killTweensOf(speaker); speaker.setAngle(0).setScale(scale); } });
    }
    spawnWave(wave) {
      const width = FIELD.right - FIELD.left, center = FIELD.left + width * wave.x, speed = this.level.speed;
      for (let n = 0; n < wave.count; n++) {
        const offset = n - (wave.count - 1) / 2, id = this.spawned++;
        let x = center, y = -30, path;
        if (wave.kind === "fighter") {
          if (wave.formation === "line") { x += offset * 56; path = enemy => { enemy.y += 150 * enemy.dt; }; }
          else if (wave.formation === "vee") { x += offset * 50; y -= Math.abs(offset) * 40; path = enemy => { enemy.y += 150 * enemy.dt; }; }
          else if (wave.formation === "column") {
            y -= n * 60;
            // Column fighters swerve once toward the craft.
            path = enemy => { if (enemy.turn === undefined && enemy.y > 140) enemy.turn = Math.sign(this.hero.x - enemy.x) * 90; enemy.y += 170 * enemy.dt; enemy.x += (enemy.turn || 0) * enemy.dt; };
          } else {
            const side = wave.x < 0.5 ? 1 : -1;
            x = side > 0 ? FIELD.left - 30 - n * 50 : FIELD.right + 30 + n * 50; y = 60;
            path = enemy => { enemy.x += side * 160 * enemy.dt; enemy.y = 60 + 70 * enemy.age + 40 * Math.sin(enemy.age * 2); };
          }
        } else if (wave.kind === "gunship") {
          x = clamp(center + offset * 160, FIELD.left + 50, FIELD.right - 50); y = -50;
          const stop = 110 + (n % 2) * 50;
          path = enemy => {
            if (enemy.age < 7 || enemy.y < stop) {
              if (enemy.y < stop) enemy.y += 90 * enemy.dt;
              else { enemy.x = clamp(enemy.homeX + Math.sin(enemy.age * 0.8) * 80, FIELD.left + 40, FIELD.right - 40); if (enemy.age >= enemy.nextFire) { enemy.nextFire = enemy.age + 1.4; this.aimed(enemy, 3, 0.25); } }
            } else enemy.y += 80 * enemy.dt;
          };
        } else {
          x = clamp(center + offset * 120, FIELD.left + 30, FIELD.right - 30); y = -30 - n * 30;
          // Turrets sit on the ground and scroll with it.
          path = enemy => { enemy.y += speed * (this.boss ? 0.3 : 1) * enemy.dt; enemy.setAngle(Phaser.Math.RadToDeg(Math.atan2(this.hero.y - enemy.y, this.hero.x - enemy.x)) - 90);
            if (enemy.y > 30 && enemy.y < H - 140 && enemy.age >= enemy.nextFire) { enemy.nextFire = enemy.age + 1.8; this.aimed(enemy, 1, 0); } };
        }
        const stats = CRAFT[wave.kind];
        const enemy = this.add.image(x, y, `${wave.kind}_w${this.level.wi}`).setDepth(wave.kind === "turret" ? 2 : 4);
        if (wave.kind !== "turret") enemy.setFlipY(true);
        Object.assign(enemy, { kind: wave.kind, id, hp: stats.hp, r: stats.r, path, age: 0, dt: 0, homeX: x, vx: 0, vy: 0,
          nextFire: wave.kind === "gunship" ? 1.2 : 0.6, fires: wave.fire, fired: false });
        this.enemies.push(enemy);
      }
    }
    aimed(from, count, spread) {
      const angle = Math.atan2(this.hero.y - from.y, this.hero.x - from.x), speed = this.level.bullet_speed;
      for (let n = 0; n < count; n++) this.fireBullet(from.x, from.y, angle + (n - (count - 1) / 2) * spread, speed);
    }
    ring(from, count, turn, speed) {
      for (let n = 0; n < count; n++) this.fireBullet(from.x, from.y + 40, turn + n * Math.PI * 2 / count, speed);
    }
    fireBullet(x, y, angle, speed) {
      this.bullets.push(Object.assign(this.add.image(x, y, "orb").setDepth(9), { vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed }));
    }
    spawnItem(x, y, kind) {
      const item = kind === "medal" ? this.add.sprite(x, y, "items", 0).play("coin-spin") : this.add.image(x, y, "items", spec.item_frames[kind]).setScale(1.3);
      this.items.push(Object.assign(item.setDepth(6), { kind, homeX: x, age: 0 }));
    }
    startBoss() {
      const name = `guardian_w${this.level.wi}`, guardian = this.level.world.guardian;
      this.boss = Object.assign(this.add.image(W / 2, -110, name).setFlipY(true).setDepth(4), { kind: "guardian", hp: this.level.boss_hp, maxHp: this.level.boss_hp,
        r: Math.min(this.textures.get(name).getSourceImage().width, 192) * 0.36, age: 0, ready: false, nextAttack: 1, pattern: 0, volleys: [], vx: 0, vy: 0 });
      this.enemies.push(this.boss);
      this.taunted = true; music(this, "guardian");
      this.say(`face_guardian_w${this.level.wi}`, `${guardian.name}: ${guardian.taunt}`, 3200);
    }
    // The guardian enters, sways across the playfield and cycles aimed fans, rings and double rings, faster when wounded.
    updateBoss(boss, dt) {
      if (!boss.ready) { boss.y += 70 * dt; if (boss.y >= 130) { boss.ready = true; this.bossBar.setVisible(true); } return; }
      boss.x = W / 2 + Math.sin(boss.age * 0.5) * 170;
      if (boss.age >= boss.nextAttack) {
        boss.nextAttack = boss.age + (boss.hp < boss.maxHp / 2 ? 1.7 : 2.3);
        const speed = this.level.bullet_speed, pattern = boss.pattern++ % 3;
        if (pattern === 0) this.aimed(boss, 5, 0.22);
        else if (pattern === 1) this.ring(boss, 12, boss.age, speed * 0.8);
        else { this.ring(boss, 10, boss.age, speed * 0.7); boss.volleys.push(boss.age + 0.4); }
      }
      if (boss.volleys.length && boss.age >= boss.volleys[0]) { boss.volleys.shift(); this.ring(boss, 10, boss.age + Math.PI / 10, this.level.bullet_speed * 0.7); }
      this.bossBar.width = (FIELD.right - FIELD.left - 40) * Math.max(0, boss.hp) / boss.maxHp;
    }
    update(time, delta) {
      if (!this.hero || this.paused || this.finished || this.intro) return;
      const dt = Math.min(delta, 50) / 1000, level = this.level;
      this.elapsed += delta;
      const scroll = level.speed * (this.boss ? 0.3 : 1);
      if (this.background) this.background.tilePositionY -= scroll * dt / this.background.tileScaleY;
      if (!this.boss) this.distance = Math.min(level.length, this.distance + level.speed * dt);
      while (this.waves.length && this.waves[0].at <= this.distance) this.spawnWave(this.waves.shift());
      while (this.pending.length && this.pending[0].at <= this.distance) {
        const item = this.pending.shift();
        this.spawnItem(FIELD.left + (FIELD.right - FIELD.left) * item.x, -20, item.kind);
      }
      if (!this.checkpoint && this.distance >= level.checkpoint) { this.checkpoint = true; this.recordProgress(); this.toast("Checkpoint reached"); }
      if (!this.boss && this.distance >= level.length) { if (level.guardian) this.startBoss(); else { this.finish(); return; } }
      if (this.finishAt && this.elapsed >= this.finishAt) { this.finish(); return; }
      if (!this.dead) this.fly(dt);
      for (const shot of this.shots) { shot.x += shot.vx * dt; shot.y += shot.vy * dt; }
      for (const bullet of this.bullets) { bullet.x += bullet.vx * dt; bullet.y += bullet.vy * dt; }
      for (const enemy of this.enemies) {
        const x = enemy.x, y = enemy.y;
        enemy.age += dt; enemy.dt = dt;
        if (enemy === this.boss) this.updateBoss(enemy, dt);
        else {
          enemy.path(enemy);
          // Fighters that may shoot fire one aimed bolt as they pass the top of the screen.
          if (enemy.kind === "fighter" && enemy.fires && !enemy.fired && enemy.y > 120) { enemy.fired = true; this.aimed(enemy, 1, 0); }
        }
        enemy.vx = (enemy.x - x) / dt; enemy.vy = (enemy.y - y) / dt;
      }
      for (const item of this.items) {
        item.age += dt;
        const dx = this.hero.x - item.x, dy = this.hero.y - item.y, near = !this.dead && Math.hypot(dx, dy) < 90;
        if (near) { item.x += Math.sign(dx) * Math.min(Math.abs(dx), 300 * dt); item.y += Math.sign(dy) * Math.min(Math.abs(dy), 300 * dt); }
        else { item.y += (item.kind === "medal" ? 90 : 70) * dt; if (item.kind !== "medal") item.x = item.homeX + Math.sin(item.age * 2) * 30; }
      }
      this.collide();
      const outside = obj => obj.y < -160 || obj.y > H + 60 || obj.x < FIELD.left - 260 || obj.x > FIELD.right + 260;
      for (const list of ["shots", "bullets", "enemies", "items"]) this[list] = this[list].filter(obj => obj.active && !(outside(obj) && obj !== this.boss && (obj.destroy(), true)));
      this.progress.width = (FIELD.left - 28) * this.distance / level.length;
    }
    fly(dt) {
      const input = this.readInput(), speed = input.run ? 150 : 300, touch = this.touch, ship = run.ship;
      let dx = (input.right ? 1 : 0) - (input.left ? 1 : 0), dy = (input.down ? 1 : 0) - (input.up ? 1 : 0);
      if (dx && dy) { dx *= Math.SQRT1_2; dy *= Math.SQRT1_2; }
      const hero = this.hero;
      hero.x = clamp(hero.x + dx * speed * dt + (touch.dx || 0), FIELD.left + 20, FIELD.right - 20);
      hero.y = clamp(hero.y + dy * speed * dt + (touch.dy || 0), 40, H - 30);
      touch.dx = touch.dy = 0;
      // Banking: the craft narrows and tilts toward its turn.
      hero.setScale(this.shipScale * (1 - 0.12 * Math.abs(dx)), this.shipScale).setAngle(dx * 6);
      this.flame.setPosition(hero.x, hero.y + 30 * this.shipScale).setScale(1, 0.8 + 0.35 * Math.abs(Math.sin(this.elapsed / 45)));
      this.core.setPosition(hero.x, hero.y).setVisible(!!input.run);
      this.shieldRing.setPosition(hero.x, hero.y).setVisible(this.shield);
      const blink = this.elapsed < this.invulnerable && Math.floor(this.elapsed / 90) % 2;
      hero.setAlpha(blink ? 0.35 : 1);
      this.drones.forEach((drone, n) => drone.setPosition(Phaser.Math.Linear(drone.x, hero.x + (n ? 44 : -44), 0.25), Phaser.Math.Linear(drone.y, hero.y + 14, 0.25)));
      if (input.fire && this.elapsed >= this.nextShot) {
        this.nextShot = this.elapsed + (ship.power >= 4 ? 90 : 120);
        const shot = (x, y, angle) => this.shots.push(Object.assign(this.add.image(x, y, "items", spec.item_frames.projectile).setDepth(3).setAngle(Phaser.Math.RadToDeg(angle)),
          { vx: Math.sin(angle) * SHOT_SPEED, vy: -Math.cos(angle) * SHOT_SPEED }));
        for (const [offset, angle] of VOLLEYS[ship.power]) shot(hero.x + offset, hero.y - 24, angle);
        for (const drone of this.drones) shot(drone.x, drone.y - 12, 0);
        if (Math.floor(this.elapsed / 240) % 2) sound(this, "shot", 0.2);
      }
      if (input.bomb && !this.previousBomb) this.bomb();
      this.previousBomb = !!input.bomb;
    }
    bomb() {
      if (!run.ship.bombs || this.dead) return;
      run.ship.bombs--; this.invulnerable = Math.max(this.invulnerable, this.elapsed + 1200); sound(this, "stomp");
      if (!save.reducedMotion && !validating) this.cameras.main.flash(250, 255, 255, 255);
      this.bullets.forEach(bullet => bullet.destroy()); this.bullets = [];
      for (const enemy of this.enemies) if (enemy.y > -10 && (enemy !== this.boss || enemy.ready)) this.damage(enemy, enemy === this.boss ? 20 : 8);
      this.showHud();
    }
    damage(enemy, amount) {
      if (!enemy.active || enemy.hp <= 0) return;
      enemy.hp -= amount;
      if (enemy.hp > 0) { enemy.setTintFill(0xffffff); this.time.delayedCall(50, () => enemy.active && enemy.clearTint()); return; }
      this.sparks.explode(enemy === this.boss ? 60 : 16, enemy.x, enemy.y);
      if (enemy === this.boss) {
        run.score += 5000; sound(this, "victory", 0.7); this.bossBar.setVisible(false); this.finishAt = this.elapsed + 1500;
        for (let n = 0; n < 5; n++) this.spawnItem(enemy.x + (n - 2) * 30, enemy.y, "medal");
        this.say("face_hero", `${this.level.world.guardian.name} is defeated! The way is open.`, 2600);
      } else {
        run.score += CRAFT[enemy.kind].score; sound(this, "stomp", 0.5);
        if (enemy.kind !== "fighter" || enemy.id % 3 === 0) for (let n = 0; n < CRAFT[enemy.kind].medals; n++) this.spawnItem(enemy.x + (n - 1) * 20, enemy.y, "medal");
      }
      // A wreck takes the craft's place: it flashes, then spins, shrinks and fades while the sparks fly.
      const big = enemy === this.boss;
      const wreck = this.add.image(enemy.x, enemy.y, enemy.texture.key).setFlipY(enemy.flipY).setAngle(enemy.angle).setScale(enemy.scaleX).setDepth(enemy.depth).setTintFill(0xffffff);
      this.time.delayedCall(70, () => wreck.active && wreck.setTint(0xff9a6a));
      this.tweens.add({ targets: wreck, angle: wreck.angle + (save.reducedMotion ? 0 : enemy.x < W / 2 ? -120 : 120), scale: enemy.scaleX * 0.3,
                        y: enemy.y + (enemy.kind === "turret" ? 0 : 30), alpha: 0, duration: big ? 1200 : 500, ease: "Quad.easeIn", onComplete: () => wreck.destroy() });
      enemy.destroy(); this.showHud();
    }
    collide() {
      for (const shot of this.shots) {
        const target = this.enemies.find(enemy => enemy.active && enemy.hp > 0 && enemy.y > -20 && (enemy !== this.boss || enemy.ready) && Math.hypot(enemy.x - shot.x, enemy.y - shot.y) < enemy.r + 8);
        if (target) { shot.destroy(); this.damage(target, 1); }
      }
      if (this.dead) return;
      const hero = this.hero;
      for (const item of this.items) if (item.active && Math.hypot(item.x - hero.x, item.y - hero.y) < 28) { item.destroy(); this.take(item.kind); }
      if (this.elapsed < this.invulnerable) return;
      const bullet = this.bullets.find(bullet => bullet.active && Math.hypot(bullet.x - hero.x, bullet.y - hero.y) < HERO_R + BULLET_R);
      // Turrets are on the ground below the craft; only flying enemies collide with it.
      const enemy = this.enemies.find(enemy => enemy.active && enemy.kind !== "turret" && Math.hypot(enemy.x - hero.x, enemy.y - hero.y) < enemy.r * 0.7 + HERO_R);
      if (bullet || enemy) { bullet?.destroy(); this.hurt(); }
    }
    take(kind) {
      if (kind === "medal") { this.collect(); return; }
      const ship = run.ship;
      run.score += 500; sound(this, "power");
      if (kind === "power") { if (ship.power < 4) { ship.power++; this.toast(`${spec.items.power.name} · power ${ship.power + 1}`); } else run.score += 1000; }
      else if (kind === "option") { if (ship.options < 2) ship.options++; else run.score += 1000; this.toast(spec.items.option.name); }
      else if (kind === "bomb") { ship.bombs = Math.min(5, ship.bombs + 1); this.toast(`${spec.items.bomb.name} · press X or B`); }
      else { this.shield = true; this.toast(spec.items.shield.name); }
      this.applyShip();
    }
    hurt() {
      if (this.dead || this.finished || this.elapsed < this.invulnerable) return;
      sound(this, "hurt");
      if (this.shield) { this.shield = false; this.invulnerable = this.elapsed + 1500; this.showHud(); return; }
      const ship = run.ship;
      this.dead = true; run.lives--; this.sparks.explode(40, this.hero.x, this.hero.y);
      [this.hero, this.flame, this.core, this.shieldRing, ...this.drones].forEach(part => part.setVisible(false));
      ship.power = Math.max(0, ship.power - 1); ship.options = Math.max(0, ship.options - 1); ship.bombs = Math.max(2, ship.bombs);
      this.recordProgress(); this.showHud();
      if (!save.reducedMotion && !validating) this.cameras.main.shake(180, 0.006);
      this.time.delayedCall(1100, () => {
        if (this.gameOver()) return;
        this.bullets.forEach(bullet => bullet.destroy()); this.bullets = [];
        this.hero.setPosition(W / 2, H - 80).setVisible(true); this.flame.setVisible(true);
        this.drones.forEach(drone => drone.setVisible(true));
        this.applyShip(); this.invulnerable = this.elapsed + 2500; this.dead = false;
      });
    }
    finish() {
      if (this.finished || this.dead) return;
      this.complete();
    }
    snapshot() {
      const ship = run.ship;
      return { index: this.index, time: this.elapsed, x: this.hero.x, y: this.hero.y, distance: this.distance, length: this.level.length,
        dead: this.dead, finished: this.finished, checkpoint: !!this.checkpoint, lives: run.lives, score: run.score, power: ship.power, options: ship.options, bombs: ship.bombs,
        shield: !!this.shield, invulnerable: this.elapsed < this.invulnerable, boss: !!this.boss,
        enemies: this.enemies.map(enemy => ({ x: enemy.x, y: enemy.y, vx: enemy.vx, vy: enemy.vy, r: enemy.r, kind: enemy.kind, hp: enemy.hp })),
        bullets: this.bullets.map(bullet => ({ x: bullet.x, y: bullet.y, vx: bullet.vx, vy: bullet.vy })),
        items: this.items.map(item => ({ x: item.x, y: item.y, kind: item.kind })) };
    }
  };
};
