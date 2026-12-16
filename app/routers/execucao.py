import uuid
from datetime import date as date_type, datetime, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import exigir_papel, get_current_user
from app.models.usuario import Usuario, PapelUsuario
from app.models.vinculo import Vinculo
from app.models.tarefa import Tarefa
from app.models.execucao import Execucao, StatusExecucao
from app.schemas.execucao import TarefaDoDiaResponse, ConcluirTarefaRequest, ExecucaoResponse
from app.jobs import marcar_tarefas_nao_realizadas

router = APIRouter(tags=["Execuções"])

DIA_SEMANA_ABREV = {0: "seg", 1: "ter", 2: "qua", 3: "qui", 4: "sex", 5: "sab", 6: "dom"}

# "Hoje" sempre no fuso do Brasil, nunca em UTC.
FUSO_BR = ZoneInfo("America/Sao_Paulo")


def hoje_br() -> date_type:
    return datetime.now(FUSO_BR).date()


@router.get("/estudantes/{estudante_id}/tarefas-do-dia", response_model=List[TarefaDoDiaResponse])
def listar_tarefas_do_dia(
    estudante_id: uuid.UUID,
    data: Optional[date_type] = Query(default=None),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    # Só quem tem vínculo ativo com o estudante pode ver as tarefas dele.
    # (Estudante inexistente também cai aqui, sem revelar se o ID existe.)
    vinculo = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario.id,
        Vinculo.estudante_id == estudante_id,
        Vinculo.ativo == True,
    ).first()
    if not vinculo:
        raise HTTPException(status_code=403, detail="Você não tem acesso a este estudante.")

    data_consulta = data or hoje_br()
    dia_abrev = DIA_SEMANA_ABREV[data_consulta.weekday()]

    # Todas as tarefas do estudante (ativas e inativas) e as execuções já
    # registradas na data. Uma consulta para cada, em vez de uma por tarefa.
    tarefas = db.query(Tarefa).filter(Tarefa.estudante_id == estudante_id).all()
    if not tarefas:
        return []

    execucoes = db.query(Execucao).filter(
        Execucao.tarefa_id.in_([t.id for t in tarefas]),
        Execucao.data == data_consulta,
    ).all()
    execucao_por_tarefa = {e.tarefa_id: e for e in execucoes}

    # Regra de exibição:
    # 1) Tarefa ativa programada para o dia da semana da data: aparece
    #    (com a execução, se houver; senão, como pendente).
    # 2) Tarefa que JÁ TEM execução registrada na data, mas saiu da programação
    #    por edição dos dias ou por desativação: aparece com o status gravado,
    #    para que o histórico não "suma". Tarefas desativadas só entram assim
    #    em datas passadas; no dia de hoje elas deixam de aparecer na hora.
    #    Nunca aparecem como pendentes, porque só entram se houver execução.
    hoje = hoje_br()
    tarefas_do_dia = [
        t for t in tarefas
        if (t.ativo and dia_abrev in t.dias_semana)
        or (t.id in execucao_por_tarefa and (t.ativo or data_consulta < hoje))
    ]
    if not tarefas_do_dia:
        return []

    # E uma consulta para os nomes de quem concluiu
    autores_ids = {
        e.concluido_por_usuario_id for e in execucoes if e.concluido_por_usuario_id
    }
    autor_por_id = {}
    if autores_ids:
        autores = db.query(Usuario).filter(Usuario.id.in_(autores_ids)).all()
        autor_por_id = {a.id: a for a in autores}

    resultado = []
    for tarefa in tarefas_do_dia:
        execucao = execucao_por_tarefa.get(tarefa.id)
        autor = (
            autor_por_id.get(execucao.concluido_por_usuario_id)
            if execucao and execucao.concluido_por_usuario_id
            else None
        )
        resultado.append(TarefaDoDiaResponse(
            tarefa_id=tarefa.id,
            titulo=tarefa.titulo,
            descricao=tarefa.descricao,
            horario_previsto=tarefa.horario_previsto,
            tipo=tarefa.tipo,
            status=execucao.status if execucao else StatusExecucao.pendente,
            execucao_id=execucao.id if execucao else None,
            concluido_em=execucao.concluido_em if execucao else None,
            concluido_por_nome=autor.nome if autor else None,
            concluido_por_papel=autor.papel if autor else None,
        ))

    resultado.sort(key=lambda t: t.horario_previsto)
    return resultado


@router.post("/execucoes/rodar-job-nao-realizadas")
def rodar_job_manualmente(
    data: Optional[date_type] = Query(default=None),
    usuario: Usuario = Depends(exigir_papel(PapelUsuario.gestor)),
):
    criadas = marcar_tarefas_nao_realizadas(data)
    return {"mensagem": f"{criadas} execuções marcadas como não realizada", "data_processada": str(data or "ontem")}


@router.post("/execucoes/concluir", response_model=ExecucaoResponse, status_code=201)
def concluir_tarefa(
    dados: ConcluirTarefaRequest,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_papel(PapelUsuario.responsavel, PapelUsuario.aluno)),
):
    tarefa = db.query(Tarefa).filter(Tarefa.id == dados.tarefa_id).first()
    if not tarefa:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada")

    vinculo = db.query(Vinculo).filter(
        Vinculo.usuario_id == usuario.id,
        Vinculo.estudante_id == tarefa.estudante_id,
        Vinculo.ativo == True,
    ).first()
    if not vinculo:
        raise HTTPException(status_code=403, detail="Usuário não está vinculado a este estudante")

    if not tarefa.ativo:
        raise HTTPException(status_code=400, detail="Esta tarefa foi desativada e não pode ser concluída.")

    # Só é possível concluir no próprio dia (data de hoje no Brasil).
    hoje = hoje_br()
    data_execucao = dados.data or hoje
    if data_execucao != hoje:
        raise HTTPException(status_code=400, detail="Só é possível concluir a tarefa no próprio dia.")

    # E só se o dia da semana de hoje estiver entre os dias programados.
    if DIA_SEMANA_ABREV[data_execucao.weekday()] not in tarefa.dias_semana:
        raise HTTPException(status_code=400, detail="Esta tarefa não está programada para hoje.")

    execucao = db.query(Execucao).filter(
        Execucao.tarefa_id == dados.tarefa_id, Execucao.data == data_execucao
    ).first()

    # Já concluída: devolve como está, sem sobrescrever horário nem autor.
    if execucao and execucao.status == StatusExecucao.concluida:
        return execucao

    if not execucao:
        execucao = Execucao(tarefa_id=dados.tarefa_id, data=data_execucao)
        db.add(execucao)

    execucao.status = StatusExecucao.concluida
    execucao.concluido_em = datetime.now(timezone.utc)
    execucao.concluido_por_usuario_id = usuario.id

    db.commit()
    db.refresh(execucao)
    return execucao