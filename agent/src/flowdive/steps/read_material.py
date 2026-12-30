"""Read a bounded slice of an authorized snapshot, including image content."""

import asyncio
import base64
from pathlib import Path

from reme_app import BaseStep, FlowError, JobContext, Ref, register

from ..components.background import BaseBackground
from ..diagnostics import log
from ..schema import ReadMaterial

PAGE = 16_384
MAX_IMAGE_BYTES = 4 << 20


def read(root: Path, request: ReadMaterial) -> tuple[str, list]:
    relative = Path(request.path)
    if request.path != "history.md" and (
        relative.is_absolute() or ".." in relative.parts or relative.parts[:1] != ("materials",)
    ):
        raise FlowError("invalid_request", "Choose history.md or an attachment under materials/.")
    path = root / relative
    try:
        if path.resolve(strict=True) != root.resolve() / relative or not path.is_file():
            raise FlowError("not_found")
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg"}:
            if request.offset or path.stat().st_size > MAX_IMAGE_BYTES:
                raise FlowError("invalid_request", "Images must be at most 4 MiB and read from offset 0.")
            mime = "png" if suffix == ".png" else "jpeg"
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            return request.path, [{"image_url": f"data:image/{mime};base64,{data}"}]
        with path.open(encoding="utf-8") as stream:
            # Text offsets are Unicode characters, not bytes.
            stream.read(min(request.offset, path.stat().st_size))
            text = stream.read(PAGE + 1)
    except (OSError, ValueError, RuntimeError) as exc:
        raise FlowError("not_found", "Missing or unreadable material.") from exc
    more = f"\n[next offset={request.offset + PAGE}]" if len(text) > PAGE else ""
    return text[:PAGE] + more, []


@register("read_material_step")
class ReadMaterialStep(BaseStep):
    input_model = ReadMaterial
    background = Ref(BaseBackground)

    async def execute(self, ctx: JobContext[ReadMaterial]) -> str:
        with log.span("tool.read_material"):
            directory = self.background.materials(ctx.request.grant)
            text, images = await asyncio.to_thread(read, directory, ctx.request)
            log("tool.material", chars=len(text), images=len(images))
        if images:
            ctx.metadata["tool_content"] = text, images
        return text
