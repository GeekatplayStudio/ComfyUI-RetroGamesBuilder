// Geekatplay Studio - Vladimir Chopine - geekatplay.com
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

async function loadPreview(frame, identity) {
  const read = async relative => {
    if (!/^(?:game\.json|runtime\.js|vendor\/(?:phaser\.min\.js|DejaVuSans\.ttf)|assets\/[a-z0-9_]+\.png|audio\/[a-z0-9_]+\.(?:wav|mp3))$/.test(relative)) throw new Error("Invalid preview asset path.");
    const response = await api.fetchApi(`/retro/play/${identity}/${relative}`);
    if (!response.ok) throw new Error(`Could not load preview file ${relative}.`);
    return response;
  };
  const dataURL = async relative => {
    const blob = await (await read(relative)).blob();
    return new Promise((resolve, reject) => {
      const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(blob);
    });
  };
  const [spec, runtime, phaser, font] = await Promise.all([
    read("game.json").then(response => response.json()), read("runtime.js").then(response => response.text()),
    read("vendor/phaser.min.js").then(response => response.text()), dataURL("vendor/DejaVuSans.ttf")
  ]);
  delete spec.replays; delete spec.validation;
  await Promise.all([spec.assets, spec.audio || {}].flatMap(group => Object.entries(group).map(async ([key, path]) => { group[key] = await dataURL(path); })));
  const json = JSON.stringify(spec).replaceAll("<", "\\u003c");
  const script = value => value.replace(/<\/script/gi, "<\\/script");
  frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>@font-face{font-family:Retro;src:url('${font}')}body{margin:0;background:#080d19;color:white}#game{width:100vw;height:100vh}canvas{display:block;image-rendering:pixelated}#notice{position:fixed;inset:0;display:grid;place-content:center}#notice[hidden]{display:none}</style></head><body><main id="game"></main><section id="notice">Loading preview…</section><script>window.RETRO_PREVIEW_SPEC=${json};</script><script>${script(phaser)}</script><script>${script(runtime)}</script></body></html>`;
}

app.registerExtension({
  name: "Geekatplay.RetroGame",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "GeekatplayRetroExport") return;
    const executed = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      executed?.apply(this, arguments);
      const result = message.retro?.[0];
      if (!result || !/^[a-f0-9]{16}$/.test(result.project)) return;
      const existing = this.retroWidget && this.widgets.includes(this.retroWidget);
      const panel = existing ? this.retroPanel : document.createElement("div");
      panel.replaceChildren();
      panel.style.cssText = "padding:10px;color:var(--input-text);background:var(--comfy-input-bg);font:13px system-ui;overflow:auto;";
      const report = document.createElement("p"); report.textContent = result.report; panel.append(report);
      for (const [label, route] of [["Play in browser", `/retro/play/${result.project}/index.html`], ["Download ZIP", `/retro/download/${result.project}`], ["Validation report", `/retro/play/${result.project}/validation.json`]]) {
        const link = document.createElement("a"); link.textContent = label; link.href = api.apiURL(route); link.target = "_blank"; link.rel = "noopener"; link.style.cssText = "margin-right:14px;color:#8dd5ff"; panel.append(link);
      }
      const frame = document.createElement("iframe");
      frame.title = "Generated game preview"; frame.sandbox = "allow-scripts";
      frame.style.cssText = "width:100%;height:280px;border:0;margin:10px 0"; panel.append(frame);
      loadPreview(frame, result.project).catch(error => { report.textContent = error.message; });
      const hint = document.createElement("p"); hint.textContent = "Open the game in a browser to save progress. The embedded preview is isolated."; panel.append(hint);
      const select = document.createElement("select"); select.setAttribute("aria-label", "Asset to regenerate"); panel.append(select);
      const regenerate = document.createElement("button"); regenerate.textContent = "Regenerate selected asset and queue"; panel.append(regenerate);
      const update = async () => {
        const response = await api.fetchApi(`/retro/project/${result.project}`);
        if (!response.ok) throw new Error("Could not load the saved game project.");
        const data = await response.json();
        if (!panel.contains(select)) return;
        for (const asset of data.assets) {
          const option = document.createElement("option"); option.value = asset.id; option.textContent = asset.id.replaceAll("_", " "); select.append(option);
          for (const state of asset.states || []) { const option = document.createElement("option"); option.value = `${asset.id}/${state}`; option.textContent = `${asset.id.replaceAll("_", " ")} · ${state} only`; select.append(option); }
        }
        for (const world of [...new Set(data.assets.map(asset => /_w(\d+)$/.exec(asset.id)?.[1]).filter(index => index !== undefined))]) {
          const option = document.createElement("option"); option.value = `world:${world}`; option.textContent = `All artwork for world ${Number(world) + 1}`; select.append(option);
        }
        const contact = document.createElement("img"); contact.alt = "Hero animation frames and collision body overlay"; contact.src = api.apiURL(`/retro/preview/${result.project}/hero/contact.png`); contact.style.cssText = "width:100%;image-rendering:pixelated;margin-top:10px";
        // Shooter crafts have no animation sheet to show.
        contact.onerror = () => contact.remove(); panel.append(contact);
        regenerate.onclick = async () => {
          regenerate.disabled = true;
          try {
            const assets = select.value.startsWith("world:") ? data.assets.filter(asset => asset.id.endsWith(`_w${select.value.split(":")[1]}`)).map(asset => asset.id) : [select.value];
            const response = await api.fetchApi(`/retro/regenerate/${result.project}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ assets }) });
            if (!response.ok) throw new Error(await response.text());
            await app.queuePrompt(0, 1, { queueNodeIds: [String(this.id)] });
            report.textContent = "Regeneration requested. Completed assets will be reused.";
          } catch (error) { report.textContent = error.message; }
          finally { regenerate.disabled = false; }
        };
      };
      update().catch(error => { report.textContent = error.message; regenerate.disabled = true; });
      this.retroPanel = panel;
      if (!existing) this.retroWidget = this.addDOMWidget("retro-preview", "preview", panel, { serialize: false });
      this.setSize([Math.max(640, this.size[0]), Math.max(1100, this.size[1])]);
    };
  }
});
