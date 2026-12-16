import uuid
from datetime import time
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from app.models.tarefa import TipoTarefa

DIAS_VALIDOS = {"seg", "ter", "qua", "qui", "sex", "sab", "dom"}
# Ordem canônica (segunda a domingo), usada para normalizar os dias na edição.
ORDEM_DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]

class TarefaCreate(BaseModel):
    estudante_id: uuid.UUID
    titulo: str
    descricao: Optional[str] = None
    horario_previsto: time
    tipo: TipoTarefa = TipoTarefa.rotina_casa
    dias_semana: List[str]

    @field_validator("dias_semana")
    @classmethod
    def validar_dias(cls, valor: List[str]) -> List[str]:
        invalidos = set(valor) - DIAS_VALIDOS
        if invalidos:
            raise ValueError(f"Dias inválidos: {invalidos}. Use: {DIAS_VALIDOS}")
        if not valor:
            raise ValueError("Informe ao menos um dia da semana")
        return valor

class TarefaUpdate(BaseModel):
    """
    Edição parcial (PATCH): só os campos enviados são alterados.
    - estudante_id NÃO é editável (mudaria o dono do histórico de execuções).
    - ativo NÃO é editável aqui: use /desativar e /reativar.
    - descricao aceita null para limpar o texto; os demais não aceitam null.
    Campos desconhecidos geram 422 (extra="forbid"), para o cliente não achar
    que alterou algo que foi ignorado.
    """
    model_config = ConfigDict(extra="forbid")

    titulo: Optional[str] = None
    descricao: Optional[str] = None
    horario_previsto: Optional[time] = None
    tipo: Optional[TipoTarefa] = None
    dias_semana: Optional[List[str]] = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: Optional[str]) -> Optional[str]:
        if valor is None:
            return valor
        valor = valor.strip()
        if not valor:
            raise ValueError("O título não pode ficar vazio")
        if len(valor) > 150:
            raise ValueError("O título deve ter no máximo 150 caracteres")
        return valor

    @field_validator("descricao")
    @classmethod
    def validar_descricao(cls, valor: Optional[str]) -> Optional[str]:
        # Texto só com espaços vira null (sem descrição).
        if valor is None:
            return valor
        valor = valor.strip()
        return valor or None

    @field_validator("dias_semana")
    @classmethod
    def validar_dias(cls, valor: Optional[List[str]]) -> Optional[List[str]]:
        if valor is None:
            return valor
        invalidos = set(valor) - DIAS_VALIDOS
        if invalidos:
            raise ValueError(f"Dias inválidos: {invalidos}. Use: {DIAS_VALIDOS}")
        if not valor:
            raise ValueError("Informe ao menos um dia da semana")
        # Remove repetidos e ordena de segunda a domingo.
        return [d for d in ORDEM_DIAS if d in set(valor)]

    @model_validator(mode="after")
    def validar_nulos(self):
        # Enviar null explicitamente só é permitido em 'descricao'.
        for campo in ("titulo", "horario_previsto", "tipo", "dias_semana"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"O campo '{campo}' não pode ser nulo")
        if not self.model_fields_set:
            raise ValueError("Informe ao menos um campo para alterar")
        return self

class TarefaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    estudante_id: uuid.UUID
    titulo: str
    descricao: Optional[str]
    horario_previsto: time
    tipo: TipoTarefa
    dias_semana: List[str]
    ativo: bool