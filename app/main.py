"""本地学习服务。"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import STATIC, router
from app.db import get_conn
from app.pipeline.orchestrator import resume_interrupted


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_conn()
    resume_interrupted()
    yield


app = FastAPI(title="DeepLecture", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(ValueError)
async def invalid_value(_request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def main() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
