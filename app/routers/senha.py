import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel, get_current_user
from app.models.usuario import Usuario, PapelUsuario
from app.schemas.usuario import PAPEIS_EQUIPE
from app.security import hash_senha, verificar_senha

router = APIRouter(tags=["Senha"])


class TrocarSenhaRequest(BaseModel):
    senha_atual: str
    nova_senha: str = Field(min_length=6)


class RedefinirSenhaRequest(BaseModel):
    nova_senha: str = Field(min_length=6)


@router.post("/auth/trocar-senha", status_code=204)
def trocar_senha(
    dados: TrocarSenhaRequest,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    """O próprio usuário logado troca a senha, informando a atual."""
    # 400 (e não 401): o painel trata 401 como sessão expirada.
    if not usuario.senha_hash or not verificar_senha(dados.senha_atual, usuario.senha_hash):
        raise HTTPException(status_code=400, detail="Senha atual incorreta.")

    if verificar_senha(dados.nova_senha, usuario.senha_hash):
        raise HTTPException(
            status_code=400,
            detail="A nova senha precisa ser diferente da atual.",
        )

    usuario.senha_hash = hash_senha(dados.nova_senha)
    db.commit()
    return Response(status_code=204)


@router.post("/usuarios/equipe/{usuario_id}/redefinir-senha", status_code=204)
def redefinir_senha_equipe(
    usuario_id: uuid.UUID,
    dados: RedefinirSenhaRequest,
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Gestor define uma nova senha para um professor ou gestor. Só gestor pode chamar."""
    membro = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not membro:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if membro.papel not in PAPEIS_EQUIPE:
        raise HTTPException(
            status_code=400,
            detail="Só é possível redefinir a senha de professores e gestores.",
        )

    membro.senha_hash = hash_senha(dados.nova_senha)
    db.commit()
    return Response(status_code=204)