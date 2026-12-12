"""Serve a prebuilt Sanadi frontend and an isolated, synthetic FastAPI demo."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.staticfiles import StaticFiles
from starlette.routing import Mount


def make_demo():
    from backend.main import app as backend

    @asynccontextmanager
    async def lifespan(app):
        async with backend.router.lifespan_context(backend):
            yield

    site = Starlette(routes=[Mount("/", app=StaticFiles(directory="frontend/dist", html=True))],
                     lifespan=lifespan)

    async def demo(scope, receive, send):
        # Strip /api exactly like the Vite and Vercel rewrites, before auth.
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            path = scope["path"][4:]
            await backend({**scope, "path": path, "raw_path": path.encode()}, receive, send)
        else:
            await site(scope, receive, send)
    return demo


if __name__ == "__main__":
    import uvicorn
    os.chdir(Path(__file__).resolve().parent)
    if os.environ.get("SANADI_MODEL_ENV"):
        from dotenv import dotenv_values
        source = dotenv_values(os.environ["SANADI_MODEL_ENV"])
        for key in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "VITALLENS_API_KEY", "CLAUDE_MODEL", "GEMINI_MODEL"):
            if source.get(key):
                os.environ.setdefault(key, source[key])
    with TemporaryDirectory(prefix="sanadi-demo-") as folder:
        os.environ.setdefault("ENV", "development")  # local demo, synthetic data
        os.environ.update(DATABASE_URL=f"sqlite:///{folder}/demo.db", SEED_ON_START="true", DEBUG="false")
        uvicorn.run(make_demo(), host="127.0.0.1", port=8188)
