import uuid
from enum import Enum
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel
from app.models.estudante import Estudante
from app.models.usuario import Usuario, PapelUsuario
from app.models.tarefa import Tarefa
from app.models.vinculo import Vinculo
from app.schemas.tarefa import TarefaCreate, TarefaResponse, TarefaUpdate

router = APIRouter(prefix="/tarefas", tags=["Tarefas"])

# Mesmos papéis que já podiam criar tarefas: só professores gerenciam.
PAPEIS_PROFESSOR = (PapelUsuario.professor_sala, PapelUsuario.professor_aee)


class SituacaoTarefa(str, Enum):
    ativas = "ativas"
    inativas = "inativas"
    todas = "todas"


def _exigir_vinculo_professor(db: Session, professor: Usuario, estudante_id: uuid.UUID) -> None:
    """O professor só gerencia tarefas de estudantes com quem tem vínculo ativo."""
    vinculo = db.query(Vinculo).filter(
        Vinculo.usuario_id == professor.id,
        Vinculo.estudante_id == estudante_id,
        Vinculo.ativo == True,
    ).first()
    if not vinculo:
        raise HTTPException(status_code=403, detail="Você não tem acesso a este estudante.")


def _buscar_tarefa_gerenciavel(db: Session, tarefa_id: uuid.UUID, professor: Usuario) -> Tarefa:
    tarefa = db.query(Tarefa).filter(Tarefa.id == tarefa_id).first()
    if not tarefa:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada")
    _exigir_vinculo_professor(db, professor, tarefa.estudante_id)
    return tarefa


@router.post("", response_model=TarefaResponse, status_code=201)
def criar_tarefa(
    dados: TarefaCreate,
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(PapelUsuario.professor_sala, PapelUsuario.professor_aee)),
):
    estudante = db.query(Estudante).filter(Estudante.id == dados.estudante_id).first()
    if not estudante:
        raise HTTPException(status_code=404, detail="Estudante não encontrado")

    tarefa = Tarefa(
        estudante_id=dados.estudante_id,
        criado_por_usuario_id=professor.id,
        titulo=dados.titulo,
        descricao=dados.descricao,
        horario_previsto=dados.horario_previsto,
        tipo=dados.tipo,
        dias_semana=dados.dias_semana,
    )
    db.add(tarefa)
    db.commit()
    db.refresh(tarefa)
    return tarefa


@router.get("", response_model=List[TarefaResponse])
def listar_tarefas_do_estudante(
    estudante_id: uuid.UUID = Query(...),
    situacao: SituacaoTarefa = Query(default=SituacaoTarefa.todas),
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(*PAPEIS_PROFESSOR)),
):
    """Lista as tarefas cadastradas de um estudante (tela de gestão do professor).
    Diferente de /tarefas-do-dia, inclui tarefas inativas quando pedido."""
    _exigir_vinculo_professor(db, professor, estudante_id)

    consulta = db.query(Tarefa).filter(Tarefa.estudante_id == estudante_id)
    if situacao == SituacaoTarefa.ativas:
        consulta = consulta.filter(Tarefa.ativo == True)
    elif situacao == SituacaoTarefa.inativas:
        consulta = consulta.filter(Tarefa.ativo == False)

    return consulta.order_by(Tarefa.ativo.desc(), Tarefa.horario_previsto, Tarefa.titulo).all()


@router.get("/{tarefa_id}", response_model=TarefaResponse)
def obter_tarefa(
    tarefa_id: uuid.UUID,
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(*PAPEIS_PROFESSOR)),
):
    return _buscar_tarefa_gerenciavel(db, tarefa_id, professor)


@router.patch("/{tarefa_id}", response_model=TarefaResponse)
def editar_tarefa(
    tarefa_id: uuid.UUID,
    dados: TarefaUpdate,
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(*PAPEIS_PROFESSOR)),
):
    """
    Edita a tarefa NO PRÓPRIO REGISTRO (mesmo id): nada é apagado ou recriado.
    As execuções não guardam horário nem dia da semana, só a data; por isso o
    histórico fica intacto e a nova programação vale a partir de agora.
    """
    tarefa = _buscar_tarefa_gerenciavel(db, tarefa_id, professor)

    for campo in dados.model_fields_set:
        setattr(tarefa, campo, getattr(dados, campo))

    db.commit()
    db.refresh(tarefa)
    return tarefa


@router.patch("/{tarefa_id}/desativar", response_model=TarefaResponse)
def desativar_tarefa(
    tarefa_id: uuid.UUID,
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(*PAPEIS_PROFESSOR)),
):
    """Desativação lógica: a tarefa e suas execuções continuam no banco.
    Idempotente: desativar uma tarefa já inativa apenas a devolve."""
    tarefa = _buscar_tarefa_gerenciavel(db, tarefa_id, professor)
    if tarefa.ativo:
        tarefa.ativo = False
        db.commit()
        db.refresh(tarefa)
    return tarefa


@router.patch("/{tarefa_id}/reativar", response_model=TarefaResponse)
def reativar_tarefa(
    tarefa_id: uuid.UUID,
    db: Session = Depends(get_db),
    professor: Usuario = Depends(exigir_papel(*PAPEIS_PROFESSOR)),
):
    """Volta a tarefa para ativa, com o mesmo id e o mesmo histórico.
    Idempotente: reativar uma tarefa já ativa apenas a devolve."""
    tarefa = _buscar_tarefa_gerenciavel(db, tarefa_id, professor)
    if not tarefa.ativo:
        tarefa.ativo = True
        db.commit()
        db.refresh(tarefa)
    return tarefa
