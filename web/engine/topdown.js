/* Geekatplay Studio - Vladimir Chopine - geekatplay.com */
/* Top-down dungeon engine: the dungeon crawler's weapons, chests, keys, armor and inventory on an overhead map of rooms,
   walked and aimed in eight directions. */
"use strict";

Retro.engines.topdown = core => {
  const { W, H, TILE, spec, levels, save, run, validating, color, text, sound, music, playAnimation } = core;
  const Dungeon = Retro.engines.dungeon(core);
  // Map tileset frames: wall face, floor, wall top and floor trap.
  const FRAME = { face: 0, floor: 2, top: 3, trap: 6 };
  // Weapon cooldowns (ms) and damage in pickup order; the spirit beam captures ghosts instead.
  const WEAPON = { blade: [380, 2], blaster: [220, 1], laser: [900, 2], throwable: [550, 3] }, ORDER = [...Object.keys(WEAPON), "spirit"];
  // Characters stand on their feet: walls, traps and blows are tested there, while shots fly LIFT pixels higher, at waist height.
  const SPEED = 170, LIFT = 24, FEET = 53 / 64;

  return class TopDown extends Dungeon {
    static controls(spec) {
      return ["Keyboard: arrows or W A S D walk · Space, X or Z attack · hold Shift to turn and aim in place · Q E or 1-5 weapon · H potion · I inventory · Esc pause",
        "Gamepad: D-pad or stick walk · A or B attack · hold X to aim in place · Y or LB weapon · LT potion · Back inventory · Start pause",
        "Touch: on-screen arrows walk, B attacks and ⇄ switches weapons",
        `Open chests for weapons, armor and the ${spec.items.key.name}. Only the ${spec.weapons.spirit.name} stops ghosts.`];
    }
    init(data) {
      super.init(data);
      this.aim = { x: 1, y: 0 }; this.knock = { x: 0, y: 0 }; this.missiles = []; this.orbs = [];
    }
    create() {
      this.physics.resume(); this.anims.resumeAll(); this.time.paused = false;
      this.physics.world.gravity.y = 0;
      const level = this.level = levels[this.index], wi = level.wi, rows = level.map, sheet = `tiles_w${wi}`;
      this.cameras.main.setBackgroundColor(level.world.background || color(0, "#16213a"));
      music(this, `w${wi}`);
      this.physics.world.setBounds(0, 0, level.width, level.height);
      // A map smaller than the screen sits in its middle.
      this.cameras.main.setBounds(Math.min(0, (level.width - W) / 2), Math.min(0, (level.height - H) / 2), Math.max(W, level.width), Math.max(H, level.height));
      if (!this.textures.exists("orb")) {
        const draw = this.make.graphics({ add: false });
        draw.fillStyle(color(4, "#ff5a8a")).fillCircle(7, 7, 7).fillStyle(0xffffff).fillCircle(7, 7, 3.5).generateTexture("orb", 14, 14).clear();
        draw.fillStyle(color(4, "#ff7a59")).fillEllipse(9, 5, 18, 10).fillStyle(0xffffff).fillEllipse(10, 5, 8, 4).generateTexture("bolt", 18, 10).destroy();
      }
      // A wall shows its stone face where floor lies below it and its darkened top elsewhere; rock that touches no floor is left to the backdrop.
      const wall = (x, y) => (rows[y]?.[x] ?? "#") === "#", solid = (x, y) => [-1, 0, 1].every(dy => [-1, 0, 1].every(dx => wall(x + dx, y + dy)));
      const map = this.make.tilemap({ data: rows.map((row, y) => [...row].map((cell, x) => cell !== "#" ? FRAME.floor : solid(x, y) ? -1 : wall(x, y + 1) ? FRAME.top : FRAME.face)),
        tileWidth: TILE, tileHeight: TILE });
      this.walls = map.createLayer(0, map.addTilesetImage("map", sheet, TILE, TILE, 0, 0), 0, 0).setCollision([FRAME.face, FRAME.top]);
      this.walls.forEachTile(tile => { if (tile.index === FRAME.top) tile.tint = 0x8a8a9a; });
      this.traps = this.physics.add.staticGroup();
      rows.forEach((row, y) => [...row].forEach((cell, x) => { if (cell === "^") this.traps.create(x * TILE + 16, y * TILE + 16, sheet, FRAME.trap).setDepth(1).body.setSize(22, 22); }));
      this.coins = this.physics.add.staticGroup();
      for (const coin of level.coins) this.coins.create(coin.x, coin.y, "items", 0).setDepth(2).play("coin-spin");
      this.chests = this.physics.add.staticGroup();
      for (const data of level.chests) this.chests.create(data.x, data.y, "chest").setDepth(3 + data.y / 10000).contents = data.contents;
      const point = level.checkpoint;
      if (this.startCheckpoint) this.checkpoint = point;
      this.flag = this.physics.add.staticImage(point.x, point.y, "flag").setOrigin(0.5, 0.85).refreshBody().setDepth(3 + point.y / 10000).setAlpha(this.checkpoint ? 1 : 0.7);
      this.exit = this.physics.add.staticImage(level.exit.x, level.exit.y, "exit").setOrigin(0.5, 0.75).refreshBody().setDepth(3);
      const spawn = this.checkpoint || level.spawn;
      this.hero = this.physics.add.sprite(spawn.x, spawn.y, "hero").setOrigin(0.5, FEET).setBodySize(22, 14).setOffset(21, 46).setCollideWorldBounds(true);
      playAnimation(this.hero, "idle");
      this.enemies = this.physics.add.group();
      level.enemies.forEach((data, n) => {
        const enemy = this.enemies.create(data.x, data.y, `${data.kind}_w${wi}`).setOrigin(0.5, FEET).setBodySize(28, 24).setOffset(18, 36);
        Object.assign(enemy, { kind: data.kind, n, homeX: data.x, homeY: data.y, hp: this.enemyHp(data.kind), hurtUntil: 0, attackUntil: 0, nextAttack: 1500,
          ethereal: data.kind === "ghost" });
        if (enemy.ethereal) enemy.setAlpha(0.8);
        if (data.kind === "guardian") { enemy.setScale(1.5); this.guardian = enemy; }
        playAnimation(enemy, "run");
      });
      this.physics.add.collider(this.hero, this.walls);
      this.physics.add.collider(this.enemies, this.walls, null, enemy => !enemy.ethereal);
      this.physics.add.collider(this.enemies, this.traps, null, enemy => !enemy.ethereal && enemy.kind !== "flyer");
      this.physics.add.overlap(this.hero, this.traps, (_, trap) => this.strike(trap.x, trap.y, 1));
      this.physics.add.overlap(this.hero, this.enemies, (_, enemy) => this.contactEnemy(enemy));
      this.physics.add.overlap(this.hero, this.coins, (_, coin) => { if (!this.dead && !this.finished) { coin.destroy(); this.collect(); } });
      this.physics.add.overlap(this.hero, this.chests, (_, chest) => this.openChest(chest));
      this.physics.add.overlap(this.hero, this.flag, () => {
        if (!this.checkpoint && !this.dead && !this.finished) { this.checkpoint = point; this.flag.setAlpha(1); this.recordProgress(); sound(this, "power", 0.6); this.toast("Checkpoint reached"); }
      });
      this.physics.add.overlap(this.hero, this.exit, () => this.finish());
      this.beam = this.add.graphics().setDepth(6);
      const lerp = save.reducedMotion ? 1 : 0.12;
      this.cameras.main.startFollow(this.hero, true, lerp, lerp); this.cameras.main.setDeadzone(120, 80);
      this.hud = text(this, 14, 10, "", 18, { backgroundColor: "#101626d8", padding: { x: 12, y: 7 } }).setScrollFactor(0).setDepth(20);
      this.showHud();
      this.keys = this.input.keyboard.addKeys("LEFT,RIGHT,UP,DOWN,W,A,S,D,SPACE,X,Z,SHIFT,H,P,ESC");
      this.input.keyboard.addCapture(["SPACE", "UP", "DOWN", "LEFT", "RIGHT", "TAB"]);
      this.input.keyboard.on("keydown-ESC", () => this.intro ? this.closeIntro() : this.togglePause());
      this.input.keyboard.on("keydown-P", () => this.togglePause());
      this.input.keyboard.on("keydown-ENTER", () => this.closeIntro());
      this.input.keyboard.on("keydown-I", () => this.toggleInventory());
      this.input.keyboard.on("keydown-TAB", () => this.toggleInventory());
      this.input.keyboard.on("keydown-Q", () => this.cycleWeapon(-1));
      this.input.keyboard.on("keydown-E", () => this.cycleWeapon(1));
      ["ONE", "TWO", "THREE", "FOUR", "FIVE"].forEach((name, index) => this.input.keyboard.on(`keydown-${name}`, () => this.selectWeapon(ORDER[index])));
      const pads = this.input.gamepad, pad = (_, b) => {
        if (b.index === 9) this.intro ? this.closeIntro() : this.togglePause(); else if (b.index === 0) this.closeIntro(); else if (b.index === 8) this.toggleInventory();
      };
      pads?.on("down", pad);
      if (!validating && this.sys.game.device.input.touch) this.touchControls();
      this.recordProgress();
      if (!validating) this.showIntro();
      this.events.once("shutdown", () => { pads?.off("down", pad); this.input.keyboard.removeAllListeners(); this.anims.resumeAll(); this.time.paused = false; });
    }
    enemyHp(kind) { return kind === "guardian" ? this.level.guardian_hp : super.enemyHp(kind); }
    // A d-pad on the left; weapon switch and attack on the right.
    touchControls() {
      for (const [name, x, y, label] of [["left", 64, H - 108, "◀"], ["right", 196, H - 108, "▶"], ["up", 130, H - 168, "▲"], ["down", 130, H - 48, "▼"]]) this.touchButton(name, x, label, y);
      this.touchButton("next", 780, "⇄"); this.touchButton("fire", 890, "B");
      const pause = this.add.circle(W - 34, 34, 22, 0xffffff, 0.16).setScrollFactor(0).setDepth(40).setInteractive();
      text(this, W - 34, 34, "II", 18).setOrigin(0.5).setScrollFactor(0).setDepth(41);
      pause.on("pointerdown", () => this.togglePause());
    }
    readInput() {
      if (validating) return this.validationInput;
      const keys = this.keys, pad = this.input.gamepad?.pad1, sx = pad ? pad.leftStick.x : 0, sy = pad ? pad.leftStick.y : 0, touch = this.touch;
      return {
        left: keys.LEFT.isDown || keys.A.isDown || !!pad?.left || sx < -0.4 || !!touch.left, right: keys.RIGHT.isDown || keys.D.isDown || !!pad?.right || sx > 0.4 || !!touch.right,
        up: keys.UP.isDown || keys.W.isDown || !!pad?.up || sy < -0.4 || !!touch.up, down: keys.DOWN.isDown || keys.S.isDown || !!pad?.down || sy > 0.4 || !!touch.down,
        fire: keys.SPACE.isDown || keys.X.isDown || keys.Z.isDown || !!pad?.A || !!pad?.B || !!touch.fire, run: keys.SHIFT.isDown || !!pad?.X,
        next: !!pad?.Y || (pad?.R1 || 0) > 0.5 || !!touch.next, prev: (pad?.L1 || 0) > 0.5, potion: keys.H.isDown || (pad?.L2 || 0) > 0.5
      };
    }
    update(time, delta) {
      if (!this.hero || this.paused || this.finished || this.intro) return;
      this.elapsed += delta;
      const hero = this.hero;
      this.moveMissiles(delta / 1000);
      for (const enemy of this.enemies.getChildren()) {
        enemy.setDepth(3 + enemy.y / 10000);
        if (enemy.active && enemy.body.enable) this.moveEnemy(enemy);
      }
      hero.setDepth(3 + hero.y / 10000);
      if (this.dead) { hero.setVelocity(0, 0); return; }
      const input = this.readInput(), dx = (input.right ? 1 : 0) - (input.left ? 1 : 0), dy = (input.down ? 1 : 0) - (input.up ? 1 : 0);
      if (dx || dy) this.aim = { x: dx, y: dy };
      if (dx) hero.setFlipX(dx < 0);
      // A staggered hero slides on its knockback; holding the aim button turns without walking.
      const stagger = this.elapsed < this.hurtUntil, speed = input.run ? 0 : dx && dy ? SPEED * Math.SQRT1_2 : SPEED;
      if (!stagger) hero.setVelocity(dx * speed, dy * speed);
      playAnimation(hero, stagger ? "hurt" : this.elapsed < this.attackUntil ? "attack" : hero.body.velocity.lengthSq() > 100 ? "run" : "idle");
      hero.setAlpha(this.elapsed < this.invulnerable && Math.floor(this.elapsed / 100) % 2 ? 0.35 : 1);
      this.act(input, delta);
    }
    // The nearest monster in reach within 30 degrees of the way the hero faces draws the attack; ghosts only draw the spirit beam.
    target(ghosts) {
      const hero = this.hero, facing = Math.atan2(this.aim.y, this.aim.x);
      let best = null, reach = ghosts ? 300 : 480;
      for (const enemy of this.enemies.getChildren()) {
        if (!enemy.active || !enemy.body.enable || enemy.ethereal !== ghosts) continue;
        const dx = enemy.x - hero.x, dy = enemy.y - hero.y, distance = Math.hypot(dx, dy);
        if (distance < reach && Math.abs(Phaser.Math.Angle.Wrap(Math.atan2(dy, dx) - facing)) < Math.PI / 6) { best = enemy; reach = distance; }
      }
      return best;
    }
    attack(input, delta) {
      const bag = run.bag, hero = this.hero, target = this.target(bag.current === "spirit");
      const angle = target ? Math.atan2(target.y - hero.y, target.x - hero.x) : Math.atan2(this.aim.y, this.aim.x), ux = Math.cos(angle), uy = Math.sin(angle);
      this.beam.clear();
      if (bag.current === "spirit") { if (input.fire) this.spiritBeam(target, ux, uy, delta); return; }
      const [cooldown, damage] = WEAPON[bag.current];
      if (!input.fire || this.elapsed - this.lastShot < cooldown) return;
      if (bag.current === "throwable" && bag.ammo <= 0) { this.lastShot = this.elapsed + 1200; this.toast(`Out of ${spec.weapons.throwable.name}`, 1200); return; }
      this.lastShot = this.elapsed; this.attackUntil = this.elapsed + 300; sound(this, "shot", 0.6);
      if (Math.abs(ux) > 0.2) hero.setFlipX(ux < 0);
      const x = hero.x + ux * 18, y = hero.y + uy * 18;
      if (bag.current === "blade") {
        const turn = Phaser.Math.RadToDeg(angle) + 45, blade = this.add.image(hero.x + ux * 28, hero.y - LIFT + uy * 28, "items", spec.item_frames.blade).setScale(1.8).setAngle(turn - 70).setDepth(6);
        this.tweens.add({ targets: blade, angle: turn + 70, duration: 150, onComplete: () => blade.destroy() });
        for (const enemy of this.struck(hero.x + ux * 36 - 42, hero.y + uy * 36 - 42, 84, 84)) this.defeatEnemy(enemy, false, damage);
      } else if (bag.current === "laser") {
        const end = this.rayEnd(x, y, ux, uy, 560), length = Math.hypot(end.x - x, end.y - y), ray = this.add.graphics().setDepth(6);
        ray.lineStyle(14, color(3, "#f2c14e"), 0.45).lineBetween(x, y - LIFT, end.x, end.y - LIFT).lineStyle(4, 0xffffff).lineBetween(x, y - LIFT, end.x, end.y - LIFT);
        this.tweens.add({ targets: ray, alpha: 0, duration: 180, onComplete: () => ray.destroy() });
        for (const enemy of this.struck(Math.min(x, end.x) - 24, Math.min(y, end.y) - 24, Math.abs(end.x - x) + 48, Math.abs(end.y - y) + 48)) {
          const along = (enemy.body.center.x - x) * ux + (enemy.body.center.y - y) * uy;
          if (along > -20 && along < length + 20 && Math.abs((enemy.body.center.y - y) * ux - (enemy.body.center.x - x) * uy) < 22) this.defeatEnemy(enemy, false, damage);
        }
      } else {
        const throwable = bag.current === "throwable", speed = throwable ? 340 : 620;
        if (throwable) { bag.ammo--; this.showHud(); }
        const shot = throwable ? this.add.image(x, y - LIFT, "items", spec.item_frames.throwable) : this.add.image(x, y - LIFT, "bolt").setRotation(angle);
        this.missiles.push(Object.assign(shot.setDepth(6), { vx: ux * speed, vy: uy * speed, damage, throwable, life: throwable ? 0.7 : 1.2 }));
      }
    }
    // The point where a ray from the feet along (ux, uy) meets a wall.
    rayEnd(x, y, ux, uy, range) {
      for (let distance = 0; distance < range; distance += 8) if (this.walls.getTileAtWorldXY(x + ux * distance, y + uy * distance)?.collides) return { x: x + ux * distance, y: y + uy * distance };
      return { x: x + ux * range, y: y + uy * range };
    }
    // Bolts and throwables are tested at the feet below them: a bolt hits the first monster or wall, a throwable bursts there or at the end of its flight.
    moveMissiles(dt) {
      this.missiles = this.missiles.filter(shot => {
        shot.x += shot.vx * dt; shot.y += shot.vy * dt; shot.life -= dt;
        if (shot.throwable) shot.angle += 540 * dt;
        const x = shot.x, y = shot.y + LIFT, enemy = this.struck(x - 6, y - 6, 12, 12)[0];
        if (!enemy && shot.life > 0 && !this.walls.getTileAtWorldXY(x, y)?.collides) return true;
        if (shot.throwable) this.explode(x, y); else if (enemy) this.defeatEnemy(enemy, false, shot.damage);
        shot.destroy(); return false;
      });
      this.orbs = this.orbs.filter(orb => {
        orb.x += orb.vx * dt; orb.y += orb.vy * dt; orb.life -= dt;
        const hit = !this.dead && Math.abs(orb.x - this.hero.x) < 14 && Math.abs(orb.y + LIFT - this.hero.y) < 14;
        if (hit) this.strike(orb.x, orb.y + LIFT, 1);
        if (!hit && orb.life > 0 && !this.walls.getTileAtWorldXY(orb.x, orb.y + LIFT)?.collides) return true;
        orb.destroy(); return false;
      });
    }
    explode(x, y) {
      const ring = this.add.circle(x, y - LIFT, 12, color(4, "#ff7a59"), 0.7).setDepth(6);
      this.tweens.add({ targets: ring, scale: 6, alpha: 0, duration: 260, onComplete: () => ring.destroy() });
      for (const enemy of this.struck(x - 72, y - 72, 144, 144)) this.defeatEnemy(enemy, false, WEAPON.throwable[1]);
      sound(this, "stomp");
    }
    spiritBeam(target, ux, uy, delta) {
      const x = this.hero.x + ux * 20, y = this.hero.y - LIFT + uy * 20;
      const endX = target ? target.x : x + ux * 300, endY = target ? target.y - LIFT : y + uy * 300;
      for (const [width, tint, alpha] of [[12, color(2, "#7b5cd6"), 0.35], [4, 0xb8fbff, 0.95]]) {
        this.beam.lineStyle(width, tint, alpha).beginPath().moveTo(x, y);
        for (let t = 0.05; t <= 1.001; t += 0.05) {
          const wave = Math.sin(t * 14 + this.elapsed / 35) * 7 * Math.sin(t * Math.PI);
          this.beam.lineTo(x + (endX - x) * t - uy * wave, y + (endY - y) * t + ux * wave);
        }
        this.beam.strokePath();
      }
      if (this.elapsed - this.lastShot > 260) { this.lastShot = this.elapsed; sound(this, "shot", 0.25); }
      this.attackUntil = this.elapsed + 120;
      if (!target) return;
      target.capture = (target.capture || 0) + delta; target.heldUntil = this.elapsed + 100; target.setTint(0xb8fbff);
      if (target.capture >= 700) { run.score += 500; this.toast(`${this.level.world.enemies.ghost.name} captured!`, 1200); this.defeatEnemy(target, true); }
    }
    contactEnemy(enemy) {
      if (!enemy.active || !enemy.body.enable || this.dead || this.finished) return;
      this.strike(enemy.x, enemy.y, enemy.kind === "guardian" ? 2 : 1);
    }
    // A blow from a point knocks the hero away from it.
    strike(x, y, damage) {
      if (this.dead || this.finished || this.elapsed < this.invulnerable) return;
      const dx = this.hero.x - x, dy = this.hero.y - y, distance = Math.hypot(dx, dy) || 1;
      this.knock = { x: dx / distance * 260, y: dy / distance * 260 };
      this.hurt(false, damage);
    }
    absorb(damage) {
      if (!super.absorb(damage)) return false;
      this.hero.setVelocity(this.knock.x, this.knock.y);
      return true;
    }
    // The exit stands in the guardian's room, so the hero can reach it during the fight.
    finish() {
      if (!this.finished && this.guardian?.body?.enable) {
        if (this.elapsed > this.lockedNotice) { this.lockedNotice = this.elapsed + 2500; this.toast(`Defeat ${this.level.world.guardian.name} to open the exit`); }
        return;
      }
      super.finish();
    }
    // Patrols pace and close in, hoppers leap at the hero, flyers swoop around it and ghosts drift through walls.
    moveEnemy(enemy) {
      if (enemy.ethereal) { this.haunt(enemy); return; }
      if (this.elapsed < enemy.hurtUntil) { playAnimation(enemy, "hurt"); return; }
      const dx = this.hero.x - enemy.x, dy = this.hero.y - enemy.y, distance = Math.hypot(dx, dy) || 1, n = enemy.n;
      let vx = 0, vy = 0;
      if (enemy.kind === "guardian") {
        if (!this.taunted && distance < 420) { this.taunted = true; music(this, "guardian"); this.say(`face_guardian_w${this.level.wi}`, `${this.level.world.guardian.name}: ${this.level.world.guardian.taunt}`, 3200); }
        if (this.taunted) {
          vx = dx / distance * 55; vy = dy / distance * 55;
          if (this.elapsed >= enemy.nextAttack) { enemy.nextAttack = this.elapsed + 2400; enemy.attackUntil = this.elapsed + 400; this.ring(enemy); }
        }
      } else if (enemy.kind === "patrol") {
        if (distance < 200) { vx = dx / distance * 70; vy = dy / distance * 70; }
        else if (n % 2) vx = Phaser.Math.Clamp((enemy.homeX + Math.sin(this.elapsed / 1400 + n) * 90 - enemy.x) * 2, -70, 70);
        else vy = Phaser.Math.Clamp((enemy.homeY + Math.sin(this.elapsed / 1400 + n) * 60 - enemy.y) * 2, -70, 70);
      } else if (enemy.kind === "hopper") {
        if (distance < 260 && (this.elapsed + n * 300) % 1200 < 350) { vx = dx / distance * 230; vy = dy / distance * 230; }
      } else if (distance < 320) {
        vx = dx / distance * 90 + Math.cos(this.elapsed / 300 + n) * 60; vy = dy / distance * 90 + Math.sin(this.elapsed / 300 + n) * 60;
      } else { vx = Math.cos(this.elapsed / 700 + n) * 50; vy = Math.sin(this.elapsed / 700 + n) * 50; }
      enemy.setVelocity(vx, vy);
      if (Math.abs(vx) > 5) enemy.setFlipX(vx < 0);
      playAnimation(enemy, this.elapsed < enemy.attackUntil ? "attack" : "run");
    }
    // The guardian fires a turning ring of orbs.
    ring(from) {
      for (let n = 0; n < 10; n++) {
        const angle = this.elapsed / 1000 + n * Math.PI / 5;
        this.orbs.push(Object.assign(this.add.image(from.x, from.y - LIFT, "orb").setDepth(6), { vx: Math.cos(angle) * 150, vy: Math.sin(angle) * 150, life: 4 }));
      }
    }
    snapshot() {
      return { ...super.snapshot(), aim: [this.aim.x, this.aim.y], guardian: !!this.guardian?.body?.enable,
        chests: this.chests.getChildren().map(chest => ({ x: chest.x, y: chest.y, contents: chest.contents, opened: !!chest.opened })),
        orbs: this.orbs.map(orb => ({ x: orb.x, y: orb.y + LIFT, vx: orb.vx, vy: orb.vy })) };
    }
  };
};
