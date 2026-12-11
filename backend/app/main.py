from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.config import get_settings
from app.rg.api import router as rg_router
from app.rg_live.api import router as rg_live_router
from app.rg_results.api import router as rg_results_router
from app.rg_results.api import stored_router as rg_stored_router


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="RegBridge API",
        summary="Reporting-guideline reuse risk-analyzer research prototype.",
        description=(
            "Decision support for reusing documents written against SPIRIT 2013, CONSORT 2010 or "
            "PRISMA 2009 under SPIRIT 2025, CONSORT 2025 or PRISMA 2020. RegBridge is a research "
            "prototype: it does not certify reporting adequacy or predict journal acceptance."
        ),
        version=__version__,
        docs_url="/docs",
        redoc_url=None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.reg_bridge_cors_origins,
        allow_origin_regex=settings.reg_bridge_cors_origin_regex,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Accept"],
    )
    application.include_router(rg_router)
    application.include_router(rg_live_router)
    application.include_router(rg_results_router)
    application.include_router(rg_stored_router)
    return application


app = create_app()
