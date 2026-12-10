/* Geekatplay Studio - Vladimir Chopine - geekatplay.com */
/* Dungeon crawler engine: the platformer engine plus weapons, chests, keys, potions, armor, an inventory and ghosts. */
"use strict";

Retro.engines.dungeon = core => {
  const { W, H, TILE, spec, run, validating, color, text, sound, playAnimation } = core;
  const Platformer = Retro.engines.platformer(core);
  // Weapons in pickup order, their cooldowns (ms) and damage, monster hit points and hero hearts.
  const WEAPONS = ["blade", "blaster", "laser", "throwable", "spirit"];
  const WEAPON = { blade: [380, 2], blaster: [220, 1], laser: [900, 2], throwable: [550, 3], spirit: [0, 0] };
  const ENEMY_HP = { patrol: 2, hopper: 2, flyer: 1, ghost: 1, guardian: 10 }, MAX_HP = 5;

  return class Dungeon extends Platformer {
    static fresh() { return { power: false, bag: { weapons: ["blade"], current: "blade", ammo: 0, potions: 0, gems: 0, armor: [] } }; }
    static controls(spec) {
      return ["Keyboard: ← → or A D move · Space, ↑, W or Z jump · Shift run · X attack · Q E or 1-5 weapon · H potion · I inventory · Esc pause",
        "Gamepad: D-pad or stick move · A jump · X run · B attack · Y or LB weapon · LT potion · Back inventory · Start pause",
        "Touch: on-screen arrows, A to jump, B to attack and ⇄ to switch weapons",
        `Open chests for weapons, armor and the ${spec.items.key.name}. Only the ${spec.weapons.spirit.name} stops ghosts.`];
    }
    init(data) {
      super.init(data);
      this.hp = MAX_HP; this.armorPoints = run.bag.armor.length; this.hasKey = false; this.inventory = null; this.lockedNotice = 0;
      this.previousNext = false; this.previousPrev = false; this.previousPotion = false; this.stompDamage = 2; this.guardianDamage = 2;
    }
    create() {
      super.create();
      if (!this.textures.exists("bolt")) {
        const bolt = this.make.graphics({ add: false });
        bolt.fillStyle(color(4, "#ff7a59")).fillEllipse(9, 5, 18, 10).fillStyle(0xffffff).fillEllipse(10, 5, 8, 4).generateTexture("bolt", 18, 10).destroy();
      }
      // Ghosts drift through walls, ignore stomps and blows, and only answer to the spirit beam.
      for (const ghost of this.enemies.getChildren().filter(enemy => enemy.kind === "ghost")) { ghost.ethereal = true; ghost.body.setAllowGravity(false); ghost.setAlpha(0.8); }
      this.bombs = this.physics.add.group();
      this.physics.add.collider(this.bombs, this.solids, bomb => this.burst(bomb));
      this.physics.add.overlap(this.bombs, this.enemies, (bomb, enemy) => { if (enemy.body.enable && !enemy.ethereal) this.burst(bomb); });
      this.chests = this.physics.add.staticGroup();
      for (const data of this.level.chests || []) this.chests.create(data.x, data.y, "chest").contents = data.contents;
      this.physics.add.overlap(this.hero, this.chests, (_, chest) => this.openChest(chest));
      this.beam = this.add.graphics().setDepth(6);
      this.keys.H = this.input.keyboard.addKey("H");
      this.input.keyboard.addCapture(["TAB"]);
      this.input.keyboard.on("keydown-I", () => this.toggleInventory());
      this.input.keyboard.on("keydown-TAB", () => this.toggleInventory());
      this.input.keyboard.on("keydown-Q", () => this.cycleWeapon(-1));
      this.input.keyboard.on("keydown-E", () => this.cycleWeapon(1));
      ["ONE", "TWO", "THREE", "FOUR", "FIVE"].forEach((name, index) => this.input.keyboard.on(`keydown-${name}`, () => this.selectWeapon(WEAPONS[index])));
      const pads = this.input.gamepad, pad = (_, b) => { if (b.index === 8) this.toggleInventory(); };
      pads?.on("down", pad);
      this.events.once("shutdown", () => pads?.off("down", pad));
    }
    enemyHp(kind) { return ENEMY_HP[kind]; }
    touchControls() {
      super.touchControls();
      this.touchButton("next", 670, "⇄");
    }
    openChest(chest) {
      if (chest.opened || this.dead || this.finished) return;
      chest.opened = true; chest.setTexture("chest_open");
      const bag = run.bag, [kind, name] = chest.contents.split(":"), item = name || kind;
      let message;
      if (kind === "weapon" && !bag.weapons.includes(name)) {
        bag.weapons.push(name); bag.current = name;
        message = `${spec.weapons[name].name}! Press X to attack, Q or E to switch`;
      } else if (kind === "weapon" && name !== "throwable") { run.score += 300; message = `${spec.items.treasure.name} +300`; }
      else if (kind === "armor") {
        if (!bag.armor.includes(name)) bag.armor.push(name);
        this.armorPoints = bag.armor.length; message = `${spec.armor[name].name} equipped · armor ${bag.armor.length}`;
      } else if (kind === "key") { this.hasKey = true; message = `${spec.items.key.name} found! The exit door is open.`; }
      else if (kind === "potion") { bag.potions = Math.min(3, bag.potions + 1); message = `${spec.items.potion.name} · press H to drink`; }
      else if (kind === "treasure") { run.score += 500; bag.gems++; message = `${spec.items.treasure.name} +500`; }
      if (name === "throwable") { bag.ammo += 5; message ??= `${spec.weapons.throwable.name} x${bag.ammo}`; }
      run.score += 100; sound(this, "power"); this.toast(message); this.showHud(); this.recordProgress();
      const icon = this.add.image(chest.x, chest.y - 24, "items", spec.item_frames[item]).setScale(1.5).setDepth(6);
      this.tweens.add({ targets: icon, y: chest.y - 84, alpha: 0, duration: 900, onComplete: () => icon.destroy() });
    }
    selectWeapon(name) {
      if (!run.bag.weapons.includes(name) || this.dead || this.finished) return;
      run.bag.current = name; this.showHud(); this.inventory && this.drawInventory();
    }
    cycleWeapon(step) { const { weapons, current } = run.bag; this.selectWeapon(weapons[(weapons.indexOf(current) + step + weapons.length) % weapons.length]); }
    drink() {
      if (!run.bag.potions || this.hp >= MAX_HP || this.dead) return;
      run.bag.potions--; this.hp = Math.min(MAX_HP, this.hp + 2); sound(this, "life"); this.toast(`${spec.items.potion.name} +2 ♥`, 1200); this.showHud();
    }
    // Live monsters whose body overlaps a rectangle; ghosts only answer to the spirit beam.
    struck(left, top, width, height) {
      const area = new Phaser.Geom.Rectangle(left, top, width, height);
      return this.enemies.getChildren().filter(enemy => enemy.active && enemy.body.enable && !enemy.ethereal &&
        Phaser.Geom.Rectangle.Overlaps(area, new Phaser.Geom.Rectangle(enemy.body.x, enemy.body.y, enemy.body.width, enemy.body.height)));
    }
    // Distance a beam travels from x along a row before it meets solid stone.
    beamEnd(x, y, facing, range) {
      let end = x + facing * range;
      for (const tile of this.solids.getChildren()) {
        if (tile.oneWay || Math.abs(tile.y - y) > TILE / 2) continue;
        const face = tile.x - facing * TILE / 2;
        if ((face - x) * facing > 0 && (face - end) * facing < 0) end = face;
      }
      return end;
    }
    burst(bomb) {
      if (!bomb.active) return;
      const ring = this.add.circle(bomb.x, bomb.y, 12, color(4, "#ff7a59"), 0.7).setDepth(6);
      this.tweens.add({ targets: ring, scale: 6, alpha: 0, duration: 260, onComplete: () => ring.destroy() });
      for (const enemy of this.struck(bomb.x - 72, bomb.y - 72, 144, 144)) this.defeatEnemy(enemy, false, WEAPON.throwable[1]);
      sound(this, "stomp"); bomb.destroy();
    }
    act(input, delta) {
      if (input.next && !this.previousNext) this.cycleWeapon(1);
      if (input.prev && !this.previousPrev) this.cycleWeapon(-1);
      if (input.potion && !this.previousPotion) this.drink();
      this.previousNext = !!input.next; this.previousPrev = !!input.prev; this.previousPotion = !!input.potion;
      this.attack(input, delta);
    }
    attack(input, delta) {
      const bag = run.bag, facing = this.hero.flipX ? -1 : 1, x = this.hero.x + facing * 18, y = this.hero.y + 6, [cooldown, damage] = WEAPON[bag.current];
      this.beam.clear();
      if (bag.current === "spirit") { if (input.fire) this.spiritBeam(facing, delta); return; }
      if (!input.fire || this.elapsed - this.lastShot < cooldown) return;
      if (bag.current === "throwable" && bag.ammo <= 0) { this.lastShot = this.elapsed + 1200; this.toast(`Out of ${spec.weapons.throwable.name}`, 1200); return; }
      this.lastShot = this.elapsed; this.attackUntil = this.elapsed + 300; sound(this, "shot", 0.6);
      if (bag.current === "blade") {
        const blade = this.add.image(x, y, "items", spec.item_frames.blade).setScale(1.8).setFlipX(facing < 0).setAngle(-70 * facing).setDepth(6);
        this.tweens.add({ targets: blade, angle: 80 * facing, x: x + facing * 22, duration: 150, onComplete: () => blade.destroy() });
        for (const enemy of this.struck(facing > 0 ? this.hero.x : this.hero.x - 78, this.hero.y - 30, 78, 66)) this.defeatEnemy(enemy, false, damage);
      } else if (bag.current === "blaster") {
        const bolt = this.shots.create(x, y, "bolt").setVelocityX(facing * 620).setFlipX(facing < 0);
        bolt.damage = damage; this.time.delayedCall(1200, () => bolt.active && bolt.destroy());
      } else if (bag.current === "laser") {
        const end = this.beamEnd(x, y, facing, 560), ray = this.add.graphics().setDepth(6);
        ray.fillStyle(color(3, "#f2c14e"), 0.45).fillRect(Math.min(x, end), y - 7, Math.abs(end - x), 14).fillStyle(0xffffff).fillRect(Math.min(x, end), y - 2, Math.abs(end - x), 4);
        this.tweens.add({ targets: ray, alpha: 0, duration: 180, onComplete: () => ray.destroy() });
        for (const enemy of this.struck(Math.min(x, end), y - 8, Math.abs(end - x), 16)) this.defeatEnemy(enemy, false, damage);
      } else {
        bag.ammo--; this.showHud();
        this.bombs.create(x, y - 10, "items", spec.item_frames.throwable).setVelocity(facing * 360, -380).setAngularVelocity(facing * 540);
      }
    }
    spiritBeam(facing, delta) {
      const x = this.hero.x + facing * 20, y = this.hero.y + 4;
      const ghosts = this.enemies.getChildren().filter(enemy => enemy.active && enemy.body.enable && enemy.ethereal
        && (enemy.x - x) * facing > -10 && Math.abs(enemy.x - x) < 300 && Math.abs(enemy.y - y) < 110);
      const target = ghosts.sort((a, b) => Math.abs(a.x - x) - Math.abs(b.x - x))[0];
      const endX = target ? target.x : x + facing * 300, endY = target ? target.y : y;
      for (const [width, tint, alpha] of [[12, color(2, "#7b5cd6"), 0.35], [4, 0xb8fbff, 0.95]]) {
        this.beam.lineStyle(width, tint, alpha).beginPath().moveTo(x, y);
        for (let t = 0.05; t <= 1.001; t += 0.05) this.beam.lineTo(x + (endX - x) * t, y + (endY - y) * t + Math.sin(t * 14 + this.elapsed / 35) * 7 * Math.sin(t * Math.PI));
        this.beam.strokePath();
      }
      if (this.elapsed - this.lastShot > 260) { this.lastShot = this.elapsed; sound(this, "shot", 0.25); }
      this.attackUntil = this.elapsed + 120;
      if (!target) return;
      target.capture = (target.capture || 0) + delta; target.heldUntil = this.elapsed + 100; target.setTint(0xb8fbff);
      if (target.capture >= 700) { run.score += 500; this.toast(`${this.level.world.enemies.ghost.name} captured!`, 1200); this.defeatEnemy(target, true); }
    }
    // Pausing while the inventory is open closes the inventory instead.
    togglePause() { if (this.inventory) this.toggleInventory(); else super.togglePause(); }
    toggleInventory() {
      if (this.inventory) {
        this.inventory.forEach(obj => obj.destroy()); this.inventory = null; this.paused = false;
        this.physics.resume(); this.anims.resumeAll(); this.time.paused = false; return;
      }
      if (this.dead || this.finished || this.intro || this.paused) return;
      this.paused = true; this.physics.pause(); this.anims.pauseAll(); this.time.paused = true;
      this.drawInventory();
    }
    // Paper doll: the hero's idle frame wearing every collected armor piece and holding the selected weapon.
    drawInventory() {
      this.inventory?.forEach(obj => obj.destroy());
      const bag = run.bag, objects = this.inventory = [], add = obj => { objects.push(obj.setScrollFactor(0).setDepth(52)); return obj; };
      if (!this.doll) {
        let top = 64, bottom = 0, left = 64, right = 0;
        for (let y = 0; y < 64; y++) for (let x = 0; x < 64; x++) if (this.textures.getPixelAlpha(x, y, "hero", 0) > 0) {
          top = Math.min(top, y); bottom = Math.max(bottom, y); left = Math.min(left, x); right = Math.max(right, x);
        }
        this.doll = { top, left, width: right - left + 1, height: bottom - top + 1 };
      }
      const box = this.doll, scale = 4, originX = 240 - 32 * scale, originY = 300 - 32 * scale;
      const at = (fx, fy) => [originX + fx * scale, originY + fy * scale];
      add(this.add.rectangle(W / 2, H / 2, W, H, 0x060b18, 0.92).setInteractive().on("pointerdown", () => this.toggleInventory()));
      add(text(this, W / 2, 18, "Inventory", 30, { color: "#ffe9a8" }).setOrigin(0.5, 0));
      add(this.add.rectangle(240, 300, 300, 360, color(2, "#6c4ce4"), 0.22).setStrokeStyle(2, 0xffffff, 0.45));
      add(this.add.image(240, 300, "hero", 0).setScale(scale));
      const wear = { body: [0.5, 0.56, 0.62, 0.92], helmet: [0.5, 0.1, 0.62, 1], shield: [0.92, 0.6, 0.42, 1] };
      for (const [name, [fx, fy, size, alpha]] of Object.entries(wear)) {
        if (!bag.armor.includes(name)) continue;
        const [x, y] = at(box.left + box.width * fx, box.top + box.height * fy);
        add(this.add.image(x, y, "items", spec.item_frames[name]).setScale(box.width * size * scale / 32).setAlpha(alpha));
      }
      const [handX, handY] = at(box.left + box.width * 0.08, box.top + box.height * 0.62);
      add(this.add.image(handX, handY, "items", spec.item_frames[bag.current]).setScale(2.6).setAngle(-30));
      const slot = (x, y, frame, label, owned, selected) => {
        add(this.add.rectangle(x, y, 64, 64, 0x101626, 0.95).setStrokeStyle(selected ? 4 : 2, selected ? 0xffde85 : 0xffffff, selected ? 1 : 0.4));
        if (frame !== undefined) add(this.add.image(x, y, "items", frame).setScale(1.7).setAlpha(owned ? 1 : 0.25));
        add(text(this, x, y + 40, label, 12, { align: "center", wordWrap: { width: 86, useAdvancedWrap: true } }).setOrigin(0.5, 0));
      };
      add(text(this, 440, 70, "Armor", 22));
      ["helmet", "body", "shield"].forEach((name, index) => slot(480 + index * 110, 140, spec.item_frames[name], spec.armor[name].name, bag.armor.includes(name), false));
      add(text(this, 440, 224, "Weapons · Q E or 1-5", 22));
      WEAPONS.forEach((name, index) => slot(480 + index * 92, 294, spec.item_frames[name], `${index + 1} ${spec.weapons[name].name}`, bag.weapons.includes(name), bag.current === name));
      add(text(this, 440, 392, [
        `${spec.items.potion.name} x${bag.potions} (H to drink) · ${spec.weapons.throwable.name} x${bag.ammo}`,
        `${spec.items.treasure.name} x${bag.gems} · ${spec.items.key.name}: ${this.hasKey ? "found" : "not found"} · Armor ${this.armorPoints}/${bag.armor.length}`,
        `Health ${"♥".repeat(Math.max(0, this.hp))}${"♡".repeat(Math.max(0, MAX_HP - this.hp))} · Score ${run.score}`
      ].join("\n"), 17, { lineSpacing: 8, wordWrap: { width: 500 } }));
      add(text(this, W / 2, H - 28, "I, Tab or Esc to close", 16).setOrigin(0.5));
    }
    showHud() {
      if (!this.hud) return;
      const bag = run.bag, weapon = spec.weapons[bag.current].name + (bag.current === "throwable" ? ` x${bag.ammo}` : "");
      this.hud.setFontSize(18).setText(`${spec.hero.name} ${"♥".repeat(Math.max(0, this.hp))}${"♡".repeat(Math.max(0, MAX_HP - this.hp))}${this.armorPoints ? " " + "◆".repeat(this.armorPoints) : ""}   ${weapon}${bag.potions ? `   ${spec.items.potion.name} x${bag.potions}` : ""}${this.hasKey ? `   ${spec.items.key.name} ✓` : ""}   SCORE ${run.score}   WORLD ${this.level.wi + 1}-${this.level.li + 1}   LIVES ${run.lives}`);
      if (this.hud.width > W - 28) this.hud.setFontSize(Math.max(11, Math.floor(18 * (W - 28) / this.hud.width)));
    }
    defeatEnemy(enemy, instant = false, damage = 1) {
      const wounded = !instant && enemy.hp > damage && this.elapsed >= enemy.hurtUntil;
      super.defeatEnemy(enemy, instant, damage);
      // Monsters reel back from a hit instead of walking into the hero.
      if (wounded && enemy.kind !== "guardian") enemy.setVelocityX(Math.sign(enemy.x - this.hero.x) * 200);
    }
    // Armor absorbs damage first and is restored on the next life or level.
    absorb(damage) {
      const absorbed = Math.min(this.armorPoints, damage);
      this.armorPoints -= absorbed; this.hp -= damage - absorbed;
      if (this.hp <= 0) return false;
      this.invulnerable = this.elapsed + 1200; this.hero.setVelocityY(-260); playAnimation(this.hero, "hurt"); this.showHud();
      return true;
    }
    respawn() {
      this.hp = MAX_HP; this.armorPoints = run.bag.armor.length;
      super.respawn();
    }
    finish() {
      if (!this.finished && !this.dead && !this.guardian?.body?.enable && this.level.locked && !this.hasKey) {
        if (this.elapsed > this.lockedNotice) { this.lockedNotice = this.elapsed + 2500; this.toast(`The door is locked. Find the ${spec.items.key.name} in a chest.`); }
        return;
      }
      super.finish();
    }
    readInput() {
      if (validating) return this.validationInput;
      const keys = this.keys, pad = this.input.gamepad?.pad1, stick = pad ? pad.leftStick.x : 0, touch = this.touch;
      return {
        left: keys.LEFT.isDown || keys.A.isDown || !!pad?.left || stick < -0.4 || !!touch.left,
        right: keys.RIGHT.isDown || keys.D.isDown || !!pad?.right || stick > 0.4 || !!touch.right,
        jump: keys.SPACE.isDown || keys.UP.isDown || keys.W.isDown || keys.Z.isDown || !!pad?.A || !!touch.jump,
        run: keys.SHIFT.isDown || !!pad?.X || !!(touch.left || touch.right),
        fire: keys.X.isDown || !!pad?.B || !!touch.fire,
        // Keyboard weapon keys are events; these cover the gamepad, touch and the validation bot.
        next: !!pad?.Y || (pad?.R1 || 0) > 0.5 || !!touch.next, prev: (pad?.L1 || 0) > 0.5,
        potion: keys.H.isDown || (pad?.L2 || 0) > 0.5
      };
    }
    moveEnemy(enemy) {
      if (enemy.ethereal) { this.haunt(enemy); return; }
      if (this.elapsed < enemy.hurtUntil) return;
      super.moveEnemy(enemy);
    }
    // Ghosts drift through walls toward a nearby hero and slow to a crawl while the spirit beam holds them.
    haunt(ghost) {
      const dx = this.hero.x - ghost.x, dy = this.hero.y - ghost.y, held = this.elapsed < (ghost.heldUntil || 0);
      if (!held) ghost.clearTint();
      const speed = held ? 12 : 48;
      if (Math.abs(dx) < 380 && Math.abs(dy) < 300) ghost.setVelocity(Math.sign(dx) * speed, Math.sign(dy) * speed * 0.6 + Math.sin(this.elapsed / 300) * 18);
      else ghost.setVelocity(Math.sin(this.elapsed / 900 + ghost.homeX) * 30, Math.cos(this.elapsed / 500) * 30);
      ghost.setFlipX(dx < 0); playAnimation(ghost, "run");
    }
    snapshot() {
      const bag = run.bag;
      return { ...super.snapshot(), hp: this.hp, weapon: bag.current, weapons: [...bag.weapons], ammo: bag.ammo, potions: bag.potions, key: !!this.hasKey };
    }
  };
};
