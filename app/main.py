from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import engine, Base
from app.models import usuario, estudante, vinculo, codigo_vinculo, tarefa, execucao
from app.routers import estudante as estudante_router
from app.routers import usuario as usuario_router
from app.routers import vinculo as vinculo_router
from app.routers import tarefa as tarefa_router
from app.routers import execucao as execucao_router
from app.routers import auth as auth_router
from app.routers import codigo_vinculo as codigo_vinculo_router
from app.routers import senha as senha_router  # NOVO
from app.scheduler import scheduler, iniciar_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    iniciar_scheduler()
    yield
    scheduler.shutdown()


app = FastAPI(title="TEA Rotina API", lifespan=lifespan)

# CORS só afeta chamadas feitas direto do navegador (ex.: Flutter Web).
# O painel Next.js chama o backend pelo servidor e o app Android não usa CORS.
LOCALHOST_REGEX = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_lista,
    allow_origin_regex=LOCALHOST_REGEX if settings.cors_allow_localhost else None,
    allow_credentials=False,  # o JWT vai no header Authorization, não em cookie
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(estudante_router.router)
app.include_router(usuario_router.router)
app.include_router(vinculo_router.router)
app.include_router(tarefa_router.router)
app.include_router(execucao_router.router)
app.include_router(auth_router.router)
app.include_router(codigo_vinculo_router.router)
app.include_router(senha_router.router)  # NOVO


@app.get("/")
def health_check():
    return {"status": "ok", "mensagem": "API da rotina TEA está rodando"}