# Geekatplay Studio - Vladimir Chopine - geekatplay.com
import json
import re
import uuid
from urllib.parse import quote

from aiohttp import web
import folder_paths
from server import PromptServer

from .backend import project_directory, write_json
from .art import state_prompts


def register_routes():
    routes = PromptServer.instance.routes

    def project(request):
        try:
            base = project_directory(folder_paths.get_output_directory(), request.match_info["identity"])
        except ValueError:
            raise web.HTTPNotFound()
        inventory = base / "source" / "inventory.json"
        if not inventory.resolve().is_relative_to(base.resolve()) or not inventory.is_file():
            raise web.HTTPNotFound()
        return base

    @routes.get("/retro/project/{identity}")
    async def details(request):
        base = project(request)
        inventory = json.loads((base / "source" / "inventory.json").read_text(encoding="utf-8"))
        return web.json_response({"assets": [{"id": item["id"], "role": item["role"],
            "states": list(state_prompts(item["role"], item["motion"])) if "motion" in item else []} for item in inventory]})

    @routes.get("/retro/play/{identity}/{relative:.*}")
    async def play(request):
        base = project(request)
        root = (base / "game").resolve()
        relative = request.match_info["relative"] or "index.html"
        file = (root / relative).resolve()
        allowed = {"index.html", "runtime.js", "game.json", "validation.json", "replays.json", "manifest.json", "CREDITS.txt", "SERVING.txt"}
        if (not file.is_relative_to(root) or not file.is_relative_to(base.resolve()) or not file.is_file()
                or (relative not in allowed and not re.fullmatch(r"(?:assets/[a-z0-9_]+\.png|audio/[a-z0-9_]+\.(?:wav|mp3)|vendor/[A-Za-z0-9_.-]+)", relative))):
            raise web.HTTPNotFound()
        return web.FileResponse(file, headers={"Cache-Control": "no-cache", "Access-Control-Allow-Origin": "*",
            "Content-Security-Policy": "default-src 'self' data: blob:; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'"})

    @routes.get("/retro/preview/{identity}/{asset}/{name}")
    async def preview(request):
        base = project(request)
        asset, name = request.match_info["asset"], request.match_info["name"]
        if not re.fullmatch(r"(?:hero|(?:patrol|hopper|flyer|guardian)_w\d+)", asset) or name not in ("contact.png", "idle.gif", "run.gif", "jump.gif", "fall.gif", "hurt.gif", "defeat.gif", "attack.gif"):
            raise web.HTTPNotFound()
        file = (base / "source" / "previews" / asset / name).resolve()
        if not file.is_relative_to(base.resolve()) or not file.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(file, headers={"Cache-Control": "no-cache"})

    @routes.get("/retro/download/{identity}")
    async def download(request):
        base = project(request)
        file = base / "game.zip"
        if not file.resolve().is_relative_to(base.resolve()) or not file.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(file, headers={"Content-Disposition": f"attachment; filename=\"retro-game.zip\"; filename*=UTF-8''{quote(base.name)}.zip"})

    @routes.post("/retro/regenerate/{identity}")
    async def regenerate(request):
        base = project(request)
        source = (base / "source").resolve()
        if not source.is_relative_to(base.resolve()):
            raise web.HTTPNotFound()
        body = await request.json()
        inventory = json.loads((source / "inventory.json").read_text(encoding="utf-8"))
        allowed = {item["id"] for item in inventory} | {"plan"}
        allowed.update(f"{item['id']}/{state}" for item in inventory if "motion" in item for state in state_prompts(item["role"], item["motion"]))
        targets = body.get("assets") if isinstance(body, dict) else None
        if not isinstance(targets, list) or not targets or any(not isinstance(target, str) or target not in allowed for target in targets):
            raise web.HTTPBadRequest(text="Select existing game assets or the plan.")
        path = source / "revisions.json"
        if not path.resolve().is_relative_to(source):
            raise web.HTTPBadRequest(text="Invalid project revision file.")
        revisions = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        revision = uuid.uuid4().hex
        revisions.update({target: revision for target in targets})
        write_json(path, revisions)
        return web.json_response({"queued": False, "assets": targets})
