"""Testes do APScheduler e do job de 'nao_realizada'."""
from datetime import date, time

from app import scheduler as scheduler_mod
from app.jobs import marcar_tarefas_nao_realizadas
from app.models.execucao import Execucao, StatusExecucao
from app.models.usuario import PapelUsuario
from tests.conftest import auth

SEG = date(2026, 12, 14)


def test_scheduler_registra_job_da_meia_noite():
    scheduler_mod.iniciar_scheduler()
    try:
        job = scheduler_mod.scheduler.get_job("marcar_nao_realizadas")
        assert job is not None
        assert job.func is marcar_tarefas_nao_realizadas
        campos = {f.name: str(f) for f in job.trigger.fields}
        assert campos["hour"] == "0" and campos["minute"] == "5"
        assert str(job.trigger.timezone) == "America/Sao_Paulo"
    finally:
        scheduler_mod.scheduler.shutdown(wait=False)


def test_job_marca_apenas_ativas_programadas_e_sem_execucao(db, fabrica):
    prof = fabrica.usuario(PapelUsuario.professor_sala)
    resp = fabrica.usuario(PapelUsuario.responsavel)
    est = fabrica.estudante()

    ativa_seg = fabrica.tarefa(est, prof, titulo="A", dias_semana=["seg"])
    ativa_ter = fabrica.tarefa(est, prof, titulo="B", dias_semana=["ter"])
    inativa_seg = fabrica.tarefa(est, prof, titulo="C", dias_semana=["seg"], ativo=False)
    concluida_seg = fabrica.tarefa(est, prof, titulo="D", dias_semana=["seg"], horario_previsto=time(9, 0))
    fabrica.execucao(concluida_seg, SEG, StatusExecucao.concluida, resp)

    assert marcar_tarefas_nao_realizadas(SEG) == 1
    db.expire_all()
    por_tarefa = {e.tarefa_id: e.status for e in db.query(Execucao).all()}
    assert por_tarefa == {
        ativa_seg.id: StatusExecucao.nao_realizada,
        concluida_seg.id: StatusExecucao.concluida,
    }
    assert ativa_ter.id not in por_tarefa and inativa_seg.id not in por_tarefa

    # Idempotente: rodar de novo não duplica (e há UNIQUE(tarefa_id, data)).
    assert marcar_tarefas_nao_realizadas(SEG) == 0
    assert db.query(Execucao).count() == 2


def test_endpoint_manual_do_job_continua_restrito_ao_gestor(client, fabrica):
    gestor = fabrica.usuario(PapelUsuario.gestor)
    prof = fabrica.usuario(PapelUsuario.professor_sala)
    r = client.post("/execucoes/rodar-job-nao-realizadas", params={"data": SEG.isoformat()},
                    headers=auth(gestor))
    assert r.status_code == 200
    r = client.post("/execucoes/rodar-job-nao-realizadas", headers=auth(prof))
    assert r.status_code == 403
