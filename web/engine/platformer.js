/* Geekatplay Studio - Vladimir Chopine - geekatplay.com */
/* Platformer engine: side-view running and jumping over tiles, stomping enemies, bumping blocks and a guardian at the exit. */
"use strict";

Retro.engines.platformer = ({ W, H, TILE, spec, levels, save, run, validating, color, text, sound, music, playAnimation, Stage }) => {
  // Tileset frames: ground top, ground fill, platform, brick, reward, used reward, hazard.
  const FRAME = { top: 0, fill: 1, platform: 2, brick: 3, wall: 3, reward: 4, power: 4, used: 5, hazard: 6 };
  // Item frames: collectible spin 0-3, projectile power-up, protection power-up, projectile.
  const ITEM = { power: 4, protection: 5, shot: 6 };

  return class Platformer extends Stage {
    static key = "Play";
    static fresh() { return { power: false }; }
    static controls() {
      return ["Keyboard: ← → or A D move · Space, ↑, W or Z jump · Shift run · X fire · Esc or P pause",
        "Gamepad: D-pad or stick move · A jump · X run · B or RB fire · Start pause",
        "Touch: on-screen arrows, A to jump and B to fire"];
    }
    init(data) {
      super.init(data);
      this.starUntil = 0; this.lastShot = -1000; this.lastGround = -1000; this.jumpQueued = -1000;
      this.previousJump = false; this.attackUntil = 0; this.hurtUntil = 0; this.stompDamage = 1; this.guardianDamage = 1;
    }
    create() {
      this.physics.resume(); this.anims.resumeAll(); this.time.paused = false;
      const level = this.level = levels[this.index], wi = level.wi, sheet = `tiles_w${wi}`;
      this.cameras.main.setBackgroundColor(level.world.background || color(0, "#16213a"));
      music(this, `w${wi}`);
      this.physics.world.setBounds(0, 0, level.width, level.height + 180);
      this.cameras.main.setBounds(0, 0, level.width, level.height);
      const backdrop = `background_w${wi}`;
      if (this.textures.exists(backdrop)) {
        const source = this.textures.get(backdrop).getSourceImage();
        this.background = this.add.tileSprite(W / 2, H / 2, W, H, backdrop).setScrollFactor(0).setTileScale(H / source.height);
      }
      this.solids = this.physics.add.staticGroup(); this.hazards = this.physics.add.staticGroup(); this.blocks = this.physics.add.staticGroup();
      const ground = new Set(level.tiles.filter(tile => tile[2] === "ground" || tile[2] === "wall").map(([x, y]) => `${x},${y}`));
      for (const [x, y, kind] of level.tiles) {
        const group = kind === "hazard" ? this.hazards : ["brick", "reward", "power"].includes(kind) ? this.blocks : this.solids;
        const frame = kind === "ground" ? (ground.has(`${x},${y - TILE}`) ? FRAME.fill : FRAME.top) : FRAME[kind];
        const tile = group.create(x + TILE / 2, y + TILE / 2, sheet, frame);
        tile.kind = kind; tile.oneWay = kind === "platform";
        if (kind === "ground" && (x / TILE) % 2) tile.setFlipX(true);
        // Faces shared with neighboring ground are internal; colliding with them snags the hero on wall seams.
        if (kind === "ground" || kind === "wall") Object.assign(tile.body.checkCollision, { up: !ground.has(`${x},${y - TILE}`), down: !ground.has(`${x},${y + TILE}`),
          left: !ground.has(`${x - TILE},${y}`), right: !ground.has(`${x + TILE},${y}`) });
      }
      const spawn = this.startCheckpoint && level.checkpoint ? level.checkpoint : level.spawn;
      if (this.startCheckpoint && level.checkpoint) this.checkpoint = level.checkpoint;
      this.hero = this.physics.add.sprite(spawn.x, spawn.y, "hero").setBodySize(26, 48).setOffset(19, 16).setMaxVelocity(340, 850).setDragX(1700).setDepth(5);
      playAnimation(this.hero, "idle");
      const land = (hero, tile) => !tile.oneWay || (hero.body.velocity.y >= 0 && hero.body.prev.y + hero.body.height <= tile.body.top + 6);
      this.physics.add.collider(this.hero, this.solids, null, land);
      this.physics.add.collider(this.hero, this.blocks, (_, block) => this.hitBlock(block));
      this.physics.add.overlap(this.hero, this.hazards, () => this.hurt());
      this.platforms = [];
      for (const data of level.moving_platforms || []) {
        const platform = this.add.tileSprite(data.x, data.y, data.width || 96, 16, sheet, FRAME.platform);
        this.physics.add.existing(platform);
        platform.body.setAllowGravity(false).setImmovable(true).setFriction(1, 0).setVelocityX(data.speed || 55);
        platform.oneWay = true; platform.homeX = data.x; platform.range = data.range || 96; platform.speed = data.speed || 55;
        this.platforms.push(platform);
      }
      this.physics.add.collider(this.hero, this.platforms, null, land);
      this.coins = this.physics.add.staticGroup();
      for (const coin of level.coins) this.coins.create(coin.x, coin.y, "items", 0).play("coin-spin");
      this.physics.add.overlap(this.hero, this.coins, (_, coin) => { if (!this.dead && !this.finished) { coin.destroy(); this.collect(); } });
      this.powerups = this.physics.add.group();
      for (const data of level.powerups || []) this.spawnPower(data.x, data.y, data.kind).body.setAllowGravity(false);
      this.physics.add.collider(this.powerups, this.solids, null, land); this.physics.add.collider(this.powerups, this.blocks);
      this.physics.add.overlap(this.hero, this.powerups, (_, item) => this.takePower(item));
      this.enemies = this.physics.add.group();
      for (const data of level.enemies) {
        const enemy = this.enemies.create(data.x, data.y, `${data.kind}_w${wi}`).setBodySize(32, 38).setOffset(16, 26).setDepth(4);
        enemy.kind = data.kind; enemy.homeX = data.x; enemy.homeY = data.y; enemy.direction = -1; enemy.hp = this.enemyHp(data.kind);
        enemy.nextAttack = 1400; enemy.attackUntil = 0; enemy.hurtUntil = 0;
        enemy.setVelocityX(-65).setMaxVelocity(240, 850); playAnimation(enemy, "run");
        if (data.kind === "flyer") enemy.body.setAllowGravity(false);
        if (data.kind === "guardian") { enemy.setScale(1.5); this.guardian = enemy; }
      }
      // Ethereal enemies drift through walls and ignore stomps and shots.
      this.physics.add.collider(this.enemies, this.solids, null, enemy => !enemy.ethereal); this.physics.add.collider(this.enemies, this.blocks);
      this.physics.add.overlap(this.hero, this.enemies, (_, enemy) => this.contactEnemy(enemy));
      this.shots = this.physics.add.group({ allowGravity: false });
      this.physics.add.collider(this.shots, this.solids, shot => shot.destroy());
      this.physics.add.collider(this.shots, this.blocks, shot => shot.destroy());
      this.physics.add.overlap(this.shots, this.enemies, (shot, enemy) => { if (enemy.body.enable && !enemy.ethereal) { shot.destroy(); this.defeatEnemy(enemy, false, shot.damage); } });
      const point = level.checkpoint;
      if (point) {
        this.flag = this.physics.add.staticImage(point.x, point.y, "flag").setAlpha(this.checkpoint ? 1 : 0.7);
        this.physics.add.overlap(this.hero, this.flag, () => {
          if (!this.checkpoint && !this.dead && !this.finished) { this.checkpoint = point; this.flag.setAlpha(1); this.recordProgress(); sound(this, "power", 0.6); this.toast("Checkpoint reached"); }
        });
      }
      this.exit = this.physics.add.staticImage(level.exit.x, level.exit.y, "exit");
      this.physics.add.overlap(this.hero, this.exit, () => this.finish());
      const lerp = save.reducedMotion ? 1 : 0.12;
      this.cameras.main.startFollow(this.hero, true, lerp, lerp); this.cameras.main.setDeadzone(130, 100);
      this.hud = text(this, 14, 10, "", 18, { backgroundColor: "#101626d8", padding: { x: 12, y: 7 } }).setScrollFactor(0).setDepth(20);
      this.showHud();
      this.keys = this.input.keyboard.addKeys("LEFT,RIGHT,UP,DOWN,SPACE,SHIFT,X,Z,A,D,W,P,ESC");
      this.input.keyboard.addCapture(["SPACE", "UP", "DOWN", "LEFT", "RIGHT"]);
      this.input.keyboard.on("keydown-ESC", () => this.intro ? this.closeIntro() : this.togglePause());
      this.input.keyboard.on("keydown-P", () => this.togglePause());
      this.input.keyboard.on("keydown-ENTER", () => this.closeIntro());
      const pads = this.input.gamepad, pad = (_, b) => { if (b.index === 9) this.intro ? this.closeIntro() : this.togglePause(); else if (b.index === 0) this.closeIntro(); };
      pads?.on("down", pad);
      if (!validating && this.sys.game.device.input.touch) this.touchControls();
      this.recordProgress();
      if (!validating) this.showIntro();
      this.events.once("shutdown", () => { pads?.off("down", pad); this.input.keyboard.removeAllListeners(); this.anims.resumeAll(); this.time.paused = false; });
    }
    enemyHp(kind) { return kind === "guardian" ? 3 : 1; }
    touchControls() {
      for (const [name, x, label] of [["left", 70, "◀"], ["right", 180, "▶"], ["fire", 780, "B"], ["jump", 890, "A"]]) this.touchButton(name, x, label);
      const pause = this.add.circle(W - 34, 34, 22, 0xffffff, 0.16).setScrollFactor(0).setDepth(40).setInteractive();
      text(this, W - 34, 34, "II", 18).setOrigin(0.5).setScrollFactor(0).setDepth(41);
      pause.on("pointerdown", () => this.togglePause());
    }
    touchButton(name, x, label, y = H - 68) {
      const pad = this.add.circle(x, y, 44, 0xffffff, 0.16).setStrokeStyle(3, 0xffffff, 0.45).setScrollFactor(0).setDepth(40).setInteractive();
      text(this, x, y, label, 26).setOrigin(0.5).setScrollFactor(0).setDepth(41);
      pad.on("pointerdown", () => { this.touch[name] = true; this.closeIntro(); });
      for (const event of ["pointerup", "pointerout"]) pad.on(event, () => { this.touch[name] = false; });
    }
    spawnPower(x, y, kind) {
      const item = this.powerups.create(x, y, "items", kind === "protection" ? ITEM.protection : ITEM.power);
      item.kind = kind;
      return item;
    }
    takePower(item) {
      if (this.dead || this.finished) return;
      if (item.kind === "protection") { this.starUntil = this.invulnerable = this.elapsed + 8000; this.toast(spec.items.protection.name); }
      else { run.power = true; this.toast(`${spec.items.power.name} · press X or B to throw ${spec.items.projectile.name}`); }
      item.destroy(); run.score += 1000; sound(this, "power"); this.showHud();
    }
    showHud() {
      if (!this.hud) return;
      this.hud.setFontSize(18).setText(`${spec.hero.name}   ${spec.items.collectible.name} x${run.coins}   SCORE ${run.score}   WORLD ${this.level.wi + 1}-${this.level.li + 1}   LIVES ${run.lives}${run.power ? `   ${spec.items.projectile.name} [X]` : ""}`);
      if (this.hud.width > W - 28) this.hud.setFontSize(Math.max(11, Math.floor(18 * (W - 28) / this.hud.width)));
    }
    hitBlock(block) {
      if (!this.hero.body.blocked.up || block.used) return;
      if (block.kind === "brick") {
        if (run.power) { block.destroy(); run.score += 50; sound(this, "bump"); this.showHud(); return; }
        sound(this, "bump", 0.6);
      } else {
        block.used = true; block.setFrame(FRAME.used);
        if (block.kind === "power") {
          // Like a classic mushroom, the power-up rises out of the block and slides off it.
          this.spawnPower(block.x, block.y - TILE, "projectile").setVelocity(this.hero.flipX ? -70 : 70, -120).setBounce(1, 0).setCollideWorldBounds(true);
          sound(this, "power", 0.6);
        }
        else {
          const pop = this.add.sprite(block.x, block.y - TILE, "items", 0).play("coin-spin");
          this.tweens.add({ targets: pop, y: block.y - TILE * 3, alpha: 0, duration: 450, onComplete: () => pop.destroy() });
          this.collect();
        }
      }
      if (!save.reducedMotion) this.tweens.add({ targets: block, y: block.y - 6, duration: 70, yoyo: true });
    }
    contactEnemy(enemy) {
      if (!enemy.active || !enemy.body.enable || this.dead || this.finished) return;
      if (this.elapsed < this.starUntil) { this.defeatEnemy(enemy, true); return; }
      if (!enemy.ethereal && this.hero.body.velocity.y > 40 && this.hero.body.bottom < enemy.body.top + 24) {
        this.hero.setVelocityY(-350); sound(this, "stomp"); this.defeatEnemy(enemy, false, this.stompDamage);
      } else this.hurt(false, enemy.kind === "guardian" ? this.guardianDamage : 1);
    }
    defeatEnemy(enemy, instant = false, damage = 1) {
      if (this.elapsed < enemy.hurtUntil) return;
      if (enemy.hp > damage && !instant) { enemy.hp -= damage; enemy.hurtUntil = this.elapsed + 250; playAnimation(enemy, "hurt"); return; }
      const guardian = enemy.kind === "guardian";
      run.score += guardian ? 1000 : 200;
      // Only the body stops: an inactive sprite would freeze instead of playing its defeat animation.
      enemy.disableBody(false, false); enemy.clearTint(); playAnimation(enemy, "defeat");
      if (!enemy.body.allowGravity && !save.reducedMotion) this.tweens.add({ targets: enemy, y: enemy.y + 40, duration: 700, ease: "Quad.easeIn" });
      this.tweens.add({ targets: enemy, alpha: 0, delay: guardian ? 1600 : 900, duration: 400, onComplete: () => enemy.destroy() });
      this.showHud();
      if (guardian) { sound(this, "victory", 0.7); this.say("face_hero", `${this.level.world.guardian.name} is defeated! The way is open.`, 2600); }
    }
    hurt(fall = false, damage = 1) {
      if (this.dead || this.finished || (!fall && this.elapsed < this.invulnerable)) return;
      sound(this, "hurt"); this.hurtUntil = this.elapsed + 250;
      if (!fall && this.absorb(damage)) return;
      this.dead = true; run.lives--; run.power = false; this.showHud(); this.hero.setVelocity(0, -300).setAccelerationX(0); playAnimation(this.hero, "defeat");
      this.hero.body.checkCollision.none = true; this.recordProgress();
      if (!save.reducedMotion && !validating) this.cameras.main.shake(180, 0.006);
      this.time.delayedCall(1100, () => { if (!this.gameOver()) this.respawn(); });
    }
    // A hit while powered up costs the power-up instead of a life.
    absorb() {
      if (!run.power) return false;
      run.power = false; this.invulnerable = this.elapsed + 1600; this.hero.setVelocityY(-220); playAnimation(this.hero, "hurt"); this.showHud();
      return true;
    }
    respawn() {
      const point = this.checkpoint || this.level.spawn;
      this.hero.enableBody(true, point.x, point.y, true, true).clearTint().setVelocity(0, 0);
      this.hero.body.checkCollision.none = false; this.invulnerable = this.elapsed + 1800; this.dead = false;
      this.lastGround = -1000; this.jumpQueued = -1000; this.showHud();
    }
    finish() {
      if (this.finished || this.dead) return;
      if (this.guardian?.body?.enable) { this.toast(`Defeat ${this.level.world.guardian.name} to open the exit`); return; }
      this.hero.setVelocity(0, 0); this.physics.pause(); this.complete();
    }
    readInput() {
      if (validating) return this.validationInput;
      const keys = this.keys, pad = this.input.gamepad?.pad1, stick = pad ? pad.leftStick.x : 0, touch = this.touch;
      return {
        left: keys.LEFT.isDown || keys.A.isDown || !!pad?.left || stick < -0.4 || !!touch.left,
        right: keys.RIGHT.isDown || keys.D.isDown || !!pad?.right || stick > 0.4 || !!touch.right,
        jump: keys.SPACE.isDown || keys.UP.isDown || keys.W.isDown || keys.Z.isDown || !!pad?.A || !!touch.jump,
        run: keys.SHIFT.isDown || !!pad?.X || !!pad?.Y || !!(touch.left || touch.right),
        fire: keys.X.isDown || !!pad?.B || (pad?.R1 || 0) > 0.5 || !!touch.fire
      };
    }
    update(time, delta) {
      if (!this.hero || this.paused || this.finished || this.intro) return;
      this.elapsed += delta;
      if (this.background) this.background.tilePositionX = this.cameras.main.scrollX * 0.25 / this.background.tileScaleX;
      if (this.dead) return;
      const body = this.hero.body, input = this.readInput();
      if (body.blocked.down || body.touching.down) this.lastGround = this.elapsed;
      if (input.jump && !this.previousJump) this.jumpQueued = this.elapsed;
      const direction = (input.right ? 1 : 0) - (input.left ? 1 : 0);
      this.hero.setAccelerationX(direction * 1700).setMaxVelocity(input.run ? 340 : 230, 850);
      if (direction) this.hero.setFlipX(direction < 0);
      if (this.elapsed - this.jumpQueued < 120 && this.elapsed - this.lastGround < 100) { this.hero.setVelocityY(-550); this.jumpQueued = -1000; this.lastGround = -1000; sound(this, "jump", 0.5); }
      if (!input.jump && this.previousJump && body.velocity.y < -180) this.hero.setVelocityY(-180);
      this.previousJump = !!input.jump;
      const state = this.elapsed < this.hurtUntil ? "hurt" : this.elapsed < this.attackUntil ? "attack" : !(body.blocked.down || body.touching.down) ? body.velocity.y < 0 ? "jump" : "fall" : Math.abs(body.velocity.x) > 15 ? "run" : "idle";
      playAnimation(this.hero, state);
      const shielded = this.elapsed < this.starUntil;
      this.hero.setAlpha(this.elapsed < this.invulnerable && !shielded ? (Math.floor(this.elapsed / 100) % 2 ? 0.35 : 1) : 1);
      if (shielded) this.hero.setTint(Math.floor(this.elapsed / 80) % 2 ? 0xfff3a0 : 0xffffff); else this.hero.clearTint();
      this.act(input, delta);
      for (const platform of this.platforms) {
        if (platform.x >= platform.homeX + platform.range) platform.body.setVelocityX(-Math.abs(platform.speed));
        else if (platform.x <= platform.homeX - platform.range) platform.body.setVelocityX(Math.abs(platform.speed));
      }
      for (const enemy of this.enemies.getChildren()) if (enemy.active && enemy.body.enable) this.moveEnemy(enemy);
      if (this.hero.y > this.level.height + 90 || this.hero.x < 0) this.hurt(true);
    }
    // The collected power-up throws a spinning projectile.
    act(input) {
      if (!run.power || !input.fire || this.elapsed - this.lastShot < 300) return;
      this.lastShot = this.elapsed; this.attackUntil = this.elapsed + 400; sound(this, "shot", 0.6);
      const shot = this.shots.create(this.hero.x + (this.hero.flipX ? -16 : 16), this.hero.y, "items", ITEM.shot).setVelocityX(this.hero.flipX ? -540 : 540).setAngularVelocity(this.hero.flipX ? -720 : 720);
      this.time.delayedCall(1600, () => { if (shot.active) shot.destroy(); });
    }
    moveEnemy(enemy) {
      if (enemy.body.blocked.left || enemy.body.blocked.right || (enemy.x > enemy.homeX + 180 && enemy.direction > 0) || (enemy.x < enemy.homeX - 180 && enemy.direction < 0)) enemy.direction *= -1;
      const guardian = enemy.kind === "guardian";
      if (guardian && !this.taunted && Math.abs(enemy.x - this.hero.x) < 460) { this.taunted = true; music(this, "guardian"); this.say(`face_guardian_w${this.level.wi}`, `${this.level.world.guardian.name}: ${this.level.world.guardian.taunt}`, 3200); }
      if (guardian && this.elapsed >= enemy.nextAttack) { enemy.attackUntil = this.elapsed + 360; enemy.nextAttack = this.elapsed + 1800; enemy.direction = this.hero.x < enemy.x ? -1 : 1; }
      enemy.setVelocityX(enemy.direction * (guardian ? this.elapsed < enemy.attackUntil ? 210 : 75 : 65)).setFlipX(enemy.direction < 0);
      playAnimation(enemy, this.elapsed < enemy.hurtUntil ? "hurt" : this.elapsed < enemy.attackUntil ? "attack" : "run");
      if (enemy.kind === "hopper" && enemy.body.blocked.down && Math.sin(this.elapsed / 300) > 0.95) enemy.setVelocityY(-300);
      if (enemy.kind === "flyer") enemy.setVelocityY(Math.cos(this.elapsed / 500) * 60);
      if (enemy.y > this.level.height + 120) { if (guardian) enemy.setPosition(enemy.homeX, enemy.homeY).setVelocity(0, 0); else enemy.destroy(); }
    }
    snapshot() {
      const hero = this.hero;
      return { index: this.index, time: this.elapsed, x: hero.x, y: hero.y, vx: hero.body.velocity.x, vy: hero.body.velocity.y,
        body: { left: hero.body.left, right: hero.body.right, top: hero.body.top, bottom: hero.body.bottom, width: hero.body.width, height: hero.body.height },
        grounded: hero.body.blocked.down || hero.body.touching.down, dead: this.dead, finished: this.finished, checkpoint: !!this.checkpoint,
        lives: run.lives, score: run.score, firePower: run.power, facing: hero.flipX ? -1 : 1,
        enemies: this.enemies.getChildren().filter(enemy => enemy.body.enable).map(enemy => ({ x: enemy.x, y: enemy.y, kind: enemy.kind, homeX: enemy.homeX, homeY: enemy.homeY,
          hp: enemy.hp || 1, vx: enemy.body.velocity.x, vy: enemy.body.velocity.y, active: true, left: enemy.body.left, right: enemy.body.right, top: enemy.body.top, bottom: enemy.body.bottom })) };
    }
  };
};
