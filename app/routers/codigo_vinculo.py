import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel
from app.models.codigo_vinculo import CodigoVinculo
from app.models.usuario import Usuario, PapelUsuario
from app.models.vinculo import Vinculo
from app.routers.estudante import gerar_codigo

router = APIRouter(prefix="/estudantes", tags=["Códigos de vínculo"])

VALIDADE_DIAS = 7

PAPEIS_EQUIPE = (
    PapelUsuario.professor_sala,
    PapelUsuario.professor_aee,
    PapelUsuario.gestor,
)


class CodigoVinculoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    codigo: str
    expira_em: datetime


def _exigir_vinculo(db: Session, usuario: Usuario, estudante_id: uuid.UUID) -> None:
    """Só quem tem vínculo ativo com o estudante mexe no código dele."""
    vinculo = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario.id,
        Vinculo.estudante_id == estudante_id,
        Vinculo.ativo == True,
    ).first()
    if not vinculo:
        raise HTTPException(status_code=403, detail="Você não tem acesso a este estudante.")


@router.get(
    "/{estudante_id}/codigo-vinculo",
    response_model=Optional[CodigoVinculoResponse],
)
def obter_codigo_ativo(
    estudante_id: uuid.UUID,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_papel(*PAPEIS_EQUIPE)),
):
    """Código ainda válido (não usado e não expirado) do estudante, ou null."""
    _exigir_vinculo(db, usuario, estudante_id)

    agora = datetime.now(timezone.utc)
    return (
        db.query(CodigoVinculo)
        .filter(
            CodigoVinculo.estudante_id == estudante_id,
            CodigoVinculo.usado == False,
            CodigoVinculo.expira_em > agora,
        )
        .order_by(CodigoVinculo.criado_em.desc())
        .first()
    )


@router.post(
    "/{estudante_id}/codigo-vinculo",
    response_model=CodigoVinculoResponse,
    status_code=201,
)
def gerar_novo_codigo(
    estudante_id: uuid.UUID,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_papel(*PAPEIS_EQUIPE)),
):
    """Gera um novo código (7 dias) e expira os anteriores ainda não usados."""
    _exigir_vinculo(db, usuario, estudante_id)

    agora = datetime.now(timezone.utc)

    # Só um código válido por vez: expira os que ainda estavam em aberto.
    db.query(CodigoVinculo).filter(
        CodigoVinculo.estudante_id == estudante_id,
        CodigoVinculo.usado == False,
        CodigoVinculo.expira_em > agora,
    ).update({CodigoVinculo.expira_em: agora}, synchronize_session=False)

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

    novo = CodigoVinculo(
        estudante_id=estudante_id,
        codigo=codigo,
        expira_em=agora + timedelta(days=VALIDADE_DIAS),
    )
    db.add(novo)
    db.commit()
    db.refresh(novo)
    return novo
