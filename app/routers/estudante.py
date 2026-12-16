import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel, get_current_user
from app.models.estudante import Estudante
from app.models.usuario import Usuario, PapelUsuario
from app.models.vinculo import Vinculo, TipoVinculo
from app.models.codigo_vinculo import CodigoVinculo
from app.schemas.estudante import (
    EstudanteCreate,
    EstudanteCreateResponse,
    EstudanteResponse,
    EstudanteVinculadoResponse,
)

router = APIRouter(prefix="/estudantes", tags=["Estudantes"])


def gerar_codigo(tamanho: int = 6) -> str:
    # secrets (e não random): o código dá acesso aos dados de uma criança,
    # então não pode ser previsível.
    caracteres = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(caracteres) for _ in range(tamanho))


@router.post("", response_model=EstudanteCreateResponse, status_code=201)
def criar_estudante(
    dados: EstudanteCreate,
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(
        PapelUsuario.professor_sala, PapelUsuario.professor_aee, PapelUsuario.gestor
    )),
):
    estudante = Estudante(
        nome=dados.nome,
        data_nascimento=dados.data_nascimento,
        ano_escolar=dados.ano_escolar,
        observacoes=dados.observacoes,
    )
    db.add(estudante)
    db.flush()

    vinculo_professor = Vinculo(
        usuario_id=professor.id,
        estudante_id=estudante.id,
        tipo_vinculo=TipoVinculo(professor.papel.value),
    )
    db.add(vinculo_professor)

    codigo = gerar_codigo()
    tentativas = 0
    while db.query(CodigoVinculo).filter(CodigoVinculo.codigo == codigo).first():
        codigo = gerar_codigo()
        tentativas += 1
        if tentativas > 5:
            db.rollback()
            raise HTTPException(
                status_code=500,
                detail="Não foi possível gerar um código único. Tente novamente.",
            )

    expira_em = datetime.now(timezone.utc) + timedelta(days=7)
    codigo_vinculo = CodigoVinculo(estudante_id=estudante.id, codigo=codigo, expira_em=expira_em)
    db.add(codigo_vinculo)

    db.commit()
    db.refresh(estudante)

    return EstudanteCreateResponse(
        estudante=EstudanteResponse.model_validate(estudante),
        codigo_vinculo=codigo,
        expira_em=expira_em.isoformat(),
    )


@router.get("", response_model=List[EstudanteVinculadoResponse])
def listar_todos_estudantes(
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Lista TODOS os estudantes. Só gestor (usado para escolher a quem vincular a equipe)."""
    return db.query(Estudante).order_by(Estudante.nome).all()


@router.get("/meus", response_model=List[EstudanteVinculadoResponse])
def listar_meus_estudantes(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    vinculos = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario.id,
        Vinculo.ativo == True,
    ).all()

    estudante_ids = [v.estudante_id for v in vinculos]
    if not estudante_ids:
        return []
    return db.query(Estudante).filter(Estudante.id.in_(estudante_ids)).all()