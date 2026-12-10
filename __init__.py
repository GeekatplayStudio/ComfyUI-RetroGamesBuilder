# Geekatplay Studio - Vladimir Chopine - geekatplay.com
from comfy_api.latest import ComfyExtension

from .nodes import RetroArt, RetroCharacters, RetroExport, RetroLevels, RetroMusic, RetroPlan
from .routes import register_routes


WEB_DIRECTORY = "./web/extension"


class RetroExtension(ComfyExtension):
    async def get_node_list(self):
        return [RetroPlan, RetroLevels, RetroCharacters, RetroArt, RetroMusic, RetroExport]


async def comfy_entrypoint():
    register_routes()
    return RetroExtension()
