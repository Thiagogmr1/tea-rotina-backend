from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel
from app.models.usuario import Usuario, PapelUsuario
from app.schemas.usuario import (
    CadastroPublicoCreate,
    EquipeCreate,
    UsuarioResponse,
    PAPEIS_EQUIPE,
)
from app.security import hash_senha

router = APIRouter(prefix="/usuarios", tags=["Usuários"])

MSG_TELEFONE_DUPLICADO = "Já existe uma conta cadastrada com este telefone."


def _salvar_usuario(
    db: Session,
    *,
    nome: str,
    papel: PapelUsuario,
    telefone: str,
    cpf: str | None,
    senha: str,
) -> Usuario:
    existente = db.query(Usuario).filter(Usuario.telefone == telefone).first()
    if existente:
        raise HTTPException(status_code=409, detail=MSG_TELEFONE_DUPLICADO)

    usuario = Usuario(
        nome=nome,
        papel=papel,
        telefone=telefone,
        cpf=cpf,
        senha_hash=hash_senha(senha),
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        # Corrida: dois cadastros simultâneos com o mesmo telefone.
        db.rollback()
        raise HTTPException(status_code=409, detail=MSG_TELEFONE_DUPLICADO)
    db.refresh(usuario)
    return usuario


@router.post("", response_model=UsuarioResponse, status_code=201)
def criar_usuario(dados: CadastroPublicoCreate, db: Session = Depends(get_db)):
    """Cadastro público (app). O papel é SEMPRE responsável, qualquer 'papel'
    enviado no corpo é ignorado."""
    return _salvar_usuario(
        db,
        nome=dados.nome,
        papel=PapelUsuario.responsavel,
        telefone=dados.telefone,
        cpf=dados.cpf,
        senha=dados.senha,
    )


@router.post("/equipe", response_model=UsuarioResponse, status_code=201)
def criar_membro_equipe(
    dados: EquipeCreate,
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Cria professor ou gestor. Só gestor pode chamar."""
    return _salvar_usuario(
        db,
        nome=dados.nome,
        papel=dados.papel,
        telefone=dados.telefone,
        cpf=dados.cpf,
        senha=dados.senha,
    )


@router.get("/equipe", response_model=List[UsuarioResponse])
def listar_equipe(
    db: Session = Depends(get_db),
    gestor: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    """Lista professores e gestores cadastrados. Só gestor pode chamar."""
    return (
        db.query(Usuario)
        .filter(Usuario.papel.in_(list(PAPEIS_EQUIPE)))
        .order_by(Usuario.nome)
        .all()
    )