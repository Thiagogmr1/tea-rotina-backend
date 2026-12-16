"""
Infraestrutura de testes.

Os testes rodam em um banco PostgreSQL SEPARADO (por padrão 'tea_rotina_test'),
criado automaticamente no mesmo servidor configurado no .env. O banco de
desenvolvimento ('tea_rotina') nunca é tocado.

Precisa ser definido ANTES de importar qualquer módulo de 'app', porque
app.database cria o engine na importação.
"""
import os
import uuid
from datetime import date, time

import pytest

NOME_BANCO_TESTE = os.environ.get("TEST_DB_NAME", "tea_rotina_test")
if not NOME_BANCO_TESTE.endswith("_test"):
    raise RuntimeError("Por segurança, o banco de testes precisa terminar com '_test'.")
os.environ["DB_NAME"] = NOME_BANCO_TESTE

import psycopg2  # noqa: E402
from psycopg2 import sql  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import settings  # noqa: E402


def _criar_banco_se_nao_existir():
    conexao = psycopg2.connect(
        host=settings.db_host, port=settings.db_port, user=settings.db_user,
        password=settings.db_password, dbname="postgres",
    )
    conexao.autocommit = True
    try:
        with conexao.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (NOME_BANCO_TESTE,))
            if not cur.fetchone():
                cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(NOME_BANCO_TESTE)))
    finally:
        conexao.close()


_criar_banco_se_nao_existir()

from app.database import Base, engine, SessionLocal  # noqa: E402
from app.models.usuario import Usuario, PapelUsuario  # noqa: E402
from app.models.estudante import Estudante  # noqa: E402
from app.models.vinculo import Vinculo, TipoVinculo  # noqa: E402
from app.models.codigo_vinculo import CodigoVinculo  # noqa: E402,F401
from app.models.tarefa import Tarefa, TipoTarefa  # noqa: E402
from app.models.execucao import Execucao, StatusExecucao  # noqa: E402
from app.security import criar_token  # noqa: E402
from app.main import app  # noqa: E402

# Os enums dos models usam create_type=False (os tipos foram criados por SQL
# no banco real), então o banco de testes os cria aqui com os mesmos nomes.
TIPOS_ENUM = {
    "papel_usuario": [p.value for p in PapelUsuario],
    "tipo_vinculo_enum": [t.value for t in TipoVinculo],
    "tipo_tarefa_enum": [t.value for t in TipoTarefa],
    "status_execucao_enum": [s.value for s in StatusExecucao],
}


@pytest.fixture(scope="session", autouse=True)
def esquema_banco():
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        for nome, valores in TIPOS_ENUM.items():
            lista = ", ".join(f"'{v}'" for v in valores)
            conn.execute(text(f"CREATE TYPE {nome} AS ENUM ({lista})"))
    Base.metadata.create_all(bind=engine)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def limpar_tabelas():
    yield
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE execucoes, tarefas, codigos_vinculo, vinculos, estudantes, usuarios CASCADE"
        ))


@pytest.fixture
def db():
    sessao = SessionLocal()
    try:
        yield sessao
    finally:
        sessao.close()


@pytest.fixture
def client():
    # Sem "with": o lifespan (que liga o APScheduler) não roda nos testes.
    return TestClient(app)


# ---------- fábricas ----------

class Fabrica:
    def __init__(self, db):
        self.db = db

    def usuario(self, papel: PapelUsuario, nome: str | None = None) -> Usuario:
        u = Usuario(nome=nome or f"{papel.value} teste", papel=papel,
                    telefone=uuid.uuid4().hex[:11])
        self.db.add(u)
        self.db.commit()
        self.db.refresh(u)
        return u

    def estudante(self, nome: str = "Aluno Teste") -> Estudante:
        e = Estudante(nome=nome, ano_escolar="3º ano")
        self.db.add(e)
        self.db.commit()
        self.db.refresh(e)
        return e

    def vincular(self, usuario: Usuario, estudante: Estudante, ativo: bool = True) -> Vinculo:
        if usuario.papel == PapelUsuario.aluno:
            tipo = TipoVinculo.aluno_titular
        else:
            tipo = TipoVinculo(usuario.papel.value)
        v = Vinculo(usuario_id=usuario.id, estudante_id=estudante.id, tipo_vinculo=tipo, ativo=ativo)
        self.db.add(v)
        self.db.commit()
        return v

    def tarefa(self, estudante: Estudante, criador: Usuario, **campos) -> Tarefa:
        dados = dict(
            titulo="Escovar os dentes", descricao="Depois do café",
            horario_previsto=time(8, 0), tipo=TipoTarefa.rotina_casa,
            dias_semana=["seg", "qua", "sex"], ativo=True,
        )
        dados.update(campos)
        t = Tarefa(estudante_id=estudante.id, criado_por_usuario_id=criador.id, **dados)
        self.db.add(t)
        self.db.commit()
        self.db.refresh(t)
        return t

    def execucao(self, tarefa: Tarefa, data: date, status: StatusExecucao,
                 concluido_por: Usuario | None = None) -> Execucao:
        e = Execucao(tarefa_id=tarefa.id, data=data, status=status,
                     concluido_por_usuario_id=concluido_por.id if concluido_por else None)
        self.db.add(e)
        self.db.commit()
        self.db.refresh(e)
        return e


@pytest.fixture
def fabrica(db):
    return Fabrica(db)


def auth(usuario: Usuario) -> dict:
    return {"Authorization": f"Bearer {criar_token(usuario.id, usuario.papel.value)}"}


@pytest.fixture
def cenario(fabrica):
    """Professor vinculado, responsável vinculado e uma tarefa seg/qua/sex às 08:00."""
    professor = fabrica.usuario(PapelUsuario.professor_sala, "Prof. Ana")
    responsavel = fabrica.usuario(PapelUsuario.responsavel, "Mãe Carla")
    estudante = fabrica.estudante()
    fabrica.vincular(professor, estudante)
    fabrica.vincular(responsavel, estudante)
    tarefa = fabrica.tarefa(estudante, professor)
    return {"professor": professor, "responsavel": responsavel,
            "estudante": estudante, "tarefa": tarefa}
