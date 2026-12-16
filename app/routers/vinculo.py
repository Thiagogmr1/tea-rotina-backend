import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel
from app.models.estudante import Estudante
from app.models.usuario import Usuario, PapelUsuario
from app.models.codigo_vinculo import CodigoVinculo
from app.models.vinculo import Vinculo, TipoVinculo
from app.schemas.estudante import EstudanteVinculadoResponse
from app.schemas.usuario import PAPEIS_EQUIPE
from app.schemas.vinculo import UsarCodigoRequest, VinculoResponse

router = APIRouter(prefix="/vinculos", tags=["Vínculos"])


class VincularEquipeRequest(BaseModel):
    usuario_id: uuid.UUID
    estudante_id: uuid.UUID


def _buscar_membro_equipe(db: Session, usuario_id: uuid.UUID) -> Usuario:
    membro = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not membro:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if membro.papel not in PAPEIS_EQUIPE:
        raise HTTPException(
            status_code=400,
            detail="Por aqui só é possível vincular professores e gestores.",
        )
    return membro


@router.post("/usar-codigo", response_model=VinculoResponse, status_code=201)
def usar_codigo(
    dados: UsarCodigoRequest,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_papel(PapelUsuario.responsavel)),
):
    codigo_vinculo = db.query(CodigoVinculo).filter(CodigoVinculo.codigo == dados.codigo).first()
    if not codigo_vinculo:
        raise HTTPException(status_code=404, detail="Código não encontrado")
    if codigo_vinculo.usado:
        raise HTTPException(status_code=400, detail="Código já foi utilizado")
    if codigo_vinculo.expira_em < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Código expirado")

    vinculo_existente = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario.id,
        Vinculo.estudante_id == codigo_vinculo.estudante_id,
    ).first()
    if vinculo_existente:
        raise HTTPException(status_code=400, detail="Usuário já vinculado a este estudante")

    vinculo = Vinculo(usuario_id=usuario.id, estudante_id=codigo_vinculo.estudante_id, tipo_vinculo=TipoVinculo.responsavel)
    db.add(vinculo)

    codigo_vinculo.usado = True
    codigo_vinculo.usado_por_usuario_id = usuario.id

    db.commit()
    db.refresh(vinculo)
    return vinculo


@router.post("/equipe", response_model=VinculoResponse, status_code=201)
def vincular_equipe(
    dados: VincularEquipeRequest,
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Liga um professor (ou gestor) a um estudante. Só gestor pode chamar."""
    membro = _buscar_membro_equipe(db, dados.usuario_id)

    estudante = db.query(Estudante).filter(Estudante.id == dados.estudante_id).first()
    if not estudante:
        raise HTTPException(status_code=404, detail="Estudante não encontrado")

    vinculo = db.query(Vinculo).filter(
        Vinculo.usuario_id == dados.usuario_id,
        Vinculo.estudante_id == dados.estudante_id,
    ).first()

    if vinculo:
        if vinculo.ativo:
            raise HTTPException(
                status_code=409,
                detail="Este usuário já está vinculado a este estudante.",
            )
        # Vínculo que tinha sido removido: reativa em vez de duplicar
        # (a tabela tem unicidade em usuario + estudante).
        vinculo.ativo = True
        vinculo.tipo_vinculo = TipoVinculo(membro.papel.value)
    else:
        vinculo = Vinculo(
            usuario_id=membro.id,
            estudante_id=estudante.id,
            tipo_vinculo=TipoVinculo(membro.papel.value),
        )
        db.add(vinculo)

    db.commit()
    db.refresh(vinculo)
    return vinculo


@router.get("/equipe/{usuario_id}", response_model=List[EstudanteVinculadoResponse])
def listar_estudantes_do_membro(
    usuario_id: uuid.UUID,
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Estudantes vinculados (ativos) a um professor ou gestor. Só gestor pode chamar."""
    _buscar_membro_equipe(db, usuario_id)

    vinculos = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario_id,
        Vinculo.ativo == True,
    ).all()
    estudante_ids = [v.estudante_id for v in vinculos]
    if not estudante_ids:
        return []
    return (
        db.query(Estudante)
        .filter(Estudante.id.in_(estudante_ids))
        .order_by(Estudante.nome)
        .all()
    )


@router.delete("/equipe/{usuario_id}/{estudante_id}", status_code=204)
def desvincular_equipe(
    usuario_id: uuid.UUID,
    estudante_id: uuid.UUID,
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Remove o vínculo de um professor/gestor com um estudante. Só gestor pode chamar."""
    _buscar_membro_equipe(db, usuario_id)

    vinculo = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario_id,
        Vinculo.estudante_id == estudante_id,
        Vinculo.ativo == True,
    ).first()
    if not vinculo:
        raise HTTPException(status_code=404, detail="Vínculo não encontrado")

    # Desativa em vez de apagar: o histórico fica preservado.
    vinculo.ativo = False
    db.commit()
    return Response(status_code=204)