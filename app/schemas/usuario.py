import uuid
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.models.usuario import PapelUsuario

# Papéis que só um gestor pode criar (equipe da escola).
PAPEIS_EQUIPE = {
    PapelUsuario.professor_sala,
    PapelUsuario.professor_aee,
    PapelUsuario.gestor,
}


class UsuarioCreate(BaseModel):
    """Schema antigo. Não é mais usado pelo router; pode apagar se nenhum outro arquivo importar."""
    nome: str
    papel: PapelUsuario
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    senha: str


class CadastroPublicoCreate(BaseModel):
    """Cadastro público (app). Não tem campo 'papel': a conta é sempre responsável."""
    nome: str
    telefone: str
    cpf: Optional[str] = None
    senha: str = Field(min_length=6)


class EquipeCreate(BaseModel):
    """Cadastro de equipe (só gestor): professores e gestores."""
    nome: str
    papel: PapelUsuario
    telefone: str
    cpf: Optional[str] = None
    senha: str = Field(min_length=6)

    @field_validator("papel")
    @classmethod
    def validar_papel(cls, valor: PapelUsuario) -> PapelUsuario:
        if valor not in PAPEIS_EQUIPE:
            raise ValueError(
                "Papel inválido. Use: professor_sala, professor_aee ou gestor."
            )
        return valor


class UsuarioResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    nome: str
    papel: PapelUsuario
    telefone: Optional[str]


class LoginRequest(BaseModel):
    telefone: str
    senha: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioResponse