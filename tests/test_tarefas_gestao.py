"""
Testes de edição, desativação e reativação de tarefas, incluindo o impacto
sobre execuções, a tela "tarefas do dia" (Flutter) e o job do APScheduler.

Datas fixas usadas (dezembro/2026):
  seg 14 | ter 15 | qua 16 (HOJE) | qui 17 | sex 18
"""
from datetime import date, time

import pytest

from app.jobs import marcar_tarefas_nao_realizadas
from app.models.execucao import Execucao, StatusExecucao
from app.models.tarefa import Tarefa
from app.models.usuario import PapelUsuario
from app.routers import execucao as execucao_router
from tests.conftest import auth

SEG, TER, QUA, QUI, SEX = (date(2026, 12, d) for d in (14, 15, 16, 17, 18))
HOJE = QUA


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(execucao_router, "hoje_br", lambda: HOJE)


def _tarefas_do_dia(client, usuario, estudante, data):
    r = client.get(f"/estudantes/{estudante.id}/tarefas-do-dia",
                   params={"data": data.isoformat()}, headers=auth(usuario))
    assert r.status_code == 200, r.text
    return r.json()


def _execucoes(db, tarefa_id):
    db.expire_all()
    return db.query(Execucao).filter(Execucao.tarefa_id == tarefa_id).order_by(Execucao.data).all()


# ======================================================================
# EDIÇÃO
# ======================================================================

class TestEdicao:
    def test_edita_titulo_descricao_horario_dias_e_tipo(self, client, db, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={
            "titulo": "  Arrumar a mochila  ",
            "descricao": "Conferir o estojo",
            "horario_previsto": "19:30",
            "dias_semana": ["ter", "qui"],
            "tipo": "dever",
        })
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo == {
            "id": str(t.id),
            "estudante_id": str(cenario["estudante"].id),
            "titulo": "Arrumar a mochila",
            "descricao": "Conferir o estojo",
            "horario_previsto": "19:30:00",
            "tipo": "dever",
            "dias_semana": ["ter", "qui"],
            "ativo": True,
        }
        db.expire_all()
        salvo = db.get(Tarefa, t.id)
        assert salvo.titulo == "Arrumar a mochila"
        assert salvo.horario_previsto == time(19, 30)
        assert salvo.dias_semana == ["ter", "qui"]

    def test_edicao_parcial_preserva_demais_campos(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"titulo": "Novo título"})
        assert r.status_code == 200
        corpo = r.json()
        assert corpo["titulo"] == "Novo título"
        assert corpo["descricao"] == "Depois do café"
        assert corpo["horario_previsto"] == "08:00:00"
        assert corpo["dias_semana"] == ["seg", "qua", "sex"]
        assert corpo["tipo"] == "rotina_casa"

    def test_descricao_null_ou_vazia_limpa_campo(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"descricao": None})
        assert r.status_code == 200 and r.json()["descricao"] is None
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"descricao": "x"})
        assert r.json()["descricao"] == "x"
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"descricao": "   "})
        assert r.json()["descricao"] is None

    def test_dias_repetidos_e_fora_de_ordem_sao_normalizados(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof),
                         json={"dias_semana": ["dom", "seg", "seg", "qua"]})
        assert r.status_code == 200
        assert r.json()["dias_semana"] == ["seg", "qua", "dom"]

    @pytest.mark.parametrize("corpo", [
        {},                                   # nada para alterar
        {"titulo": ""},
        {"titulo": "   "},
        {"titulo": "x" * 151},
        {"titulo": None},
        {"horario_previsto": None},
        {"horario_previsto": "25:00"},
        {"dias_semana": []},
        {"dias_semana": None},
        {"dias_semana": ["segunda"]},
        {"tipo": "outro"},
        {"tipo": None},
        {"estudante_id": "00000000-0000-0000-0000-000000000000"},  # não editável
        {"ativo": False},                      # usar /desativar
    ])
    def test_validacoes_retornam_422_sem_alterar(self, client, db, cenario, corpo):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json=corpo)
        assert r.status_code == 422, r.text
        db.expire_all()
        salvo = db.get(Tarefa, t.id)
        assert salvo.titulo == "Escovar os dentes"
        assert salvo.dias_semana == ["seg", "qua", "sex"]
        assert salvo.ativo is True

    def test_edicao_nao_cria_nem_apaga_tarefas(self, client, db, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        for i in range(3):
            r = client.patch(f"/tarefas/{t.id}", headers=auth(prof),
                             json={"titulo": f"v{i}", "dias_semana": ["ter"]})
            assert r.status_code == 200
            assert r.json()["id"] == str(t.id)
        assert db.query(Tarefa).count() == 1

    def test_edicao_preserva_execucoes_anteriores(self, client, db, cenario, fabrica):
        t, prof, resp = cenario["tarefa"], cenario["professor"], cenario["responsavel"]
        e1 = fabrica.execucao(t, SEG, StatusExecucao.concluida, resp)
        e2 = fabrica.execucao(t, date(2026, 12, 11), StatusExecucao.nao_realizada)  # sex
        antes = [(e.id, e.data, e.status, e.concluido_por_usuario_id) for e in _execucoes(db, t.id)]

        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={
            "titulo": "Outro", "horario_previsto": "10:00", "dias_semana": ["ter", "qui"],
        })
        assert r.status_code == 200

        depois = [(e.id, e.data, e.status, e.concluido_por_usuario_id) for e in _execucoes(db, t.id)]
        assert depois == antes
        assert {e1.id, e2.id} == {x[0] for x in depois}

    def test_historico_continua_visivel_apos_remover_o_dia(self, client, cenario, fabrica):
        """Segunda saiu da programação, mas a execução de segunda continua no histórico."""
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        fabrica.execucao(t, SEG, StatusExecucao.concluida, resp)
        client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"dias_semana": ["ter", "qui"]})

        itens = _tarefas_do_dia(client, resp, est, SEG)
        assert len(itens) == 1
        assert itens[0]["status"] == "concluida"
        assert itens[0]["concluido_por_nome"] == "Mãe Carla"

    def test_programacao_futura_segue_os_novos_dias_e_horario(self, client, cenario):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        # Antes: seg/qua/sex
        assert len(_tarefas_do_dia(client, resp, est, SEX)) == 1
        assert _tarefas_do_dia(client, resp, est, QUI) == []

        client.patch(f"/tarefas/{t.id}", headers=auth(prof),
                     json={"dias_semana": ["ter", "qui"], "horario_previsto": "18:15", "titulo": "Ler"})

        assert _tarefas_do_dia(client, resp, est, SEX) == []
        itens = _tarefas_do_dia(client, resp, est, QUI)
        assert len(itens) == 1
        assert itens[0]["titulo"] == "Ler"
        assert itens[0]["horario_previsto"] == "18:15:00"
        assert itens[0]["status"] == "pendente"

    def test_tarefas_do_dia_reordenam_pelo_novo_horario(self, client, cenario, fabrica):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        outra = fabrica.tarefa(est, prof, titulo="Almoçar", horario_previsto=time(12, 0))
        assert [i["titulo"] for i in _tarefas_do_dia(client, resp, est, SEX)] == ["Escovar os dentes", "Almoçar"]
        client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"horario_previsto": "20:00"})
        assert [i["titulo"] for i in _tarefas_do_dia(client, resp, est, SEX)] == ["Almoçar", "Escovar os dentes"]
        assert outra.id

    def test_remover_hoje_impede_concluir_e_adicionar_hoje_permite(self, client, cenario):
        t, prof, resp = cenario["tarefa"], cenario["professor"], cenario["responsavel"]
        client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"dias_semana": ["seg"]})
        r = client.post("/execucoes/concluir", headers=auth(resp), json={"tarefa_id": str(t.id)})
        assert r.status_code == 400

        client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"dias_semana": ["seg", "qua"]})
        r = client.post("/execucoes/concluir", headers=auth(resp), json={"tarefa_id": str(t.id)})
        assert r.status_code == 201

    def test_edicao_apos_concluir_hoje_nao_duplica_execucao(self, client, db, cenario):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        r = client.post("/execucoes/concluir", headers=auth(resp), json={"tarefa_id": str(t.id)})
        assert r.status_code == 201
        exec_id = r.json()["id"]

        client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"horario_previsto": "21:00", "titulo": "Banho"})
        r2 = client.post("/execucoes/concluir", headers=auth(resp), json={"tarefa_id": str(t.id)})
        assert r2.status_code == 201 and r2.json()["id"] == exec_id

        execs = _execucoes(db, t.id)
        assert len(execs) == 1
        itens = _tarefas_do_dia(client, resp, est, HOJE)
        assert len(itens) == 1 and itens[0]["status"] == "concluida" and itens[0]["titulo"] == "Banho"

    def test_job_apos_edicao_usa_os_novos_dias_sem_duplicar(self, client, db, cenario, fabrica):
        t, prof, resp = cenario["tarefa"], cenario["professor"], cenario["responsavel"]
        fabrica.execucao(t, SEG, StatusExecucao.concluida, resp)
        client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"dias_semana": ["seg", "ter"]})

        assert marcar_tarefas_nao_realizadas(SEG) == 0   # já concluída: não sobrescreve
        assert marcar_tarefas_nao_realizadas(TER) == 1   # dia novo, sem execução
        assert marcar_tarefas_nao_realizadas(TER) == 0   # rodar de novo não duplica
        assert marcar_tarefas_nao_realizadas(date(2026, 12, 11)) == 0  # sex saiu da programação

        status_por_data = {e.data: e.status for e in _execucoes(db, t.id)}
        assert status_por_data == {SEG: StatusExecucao.concluida, TER: StatusExecucao.nao_realizada}


# ======================================================================
# DESATIVAÇÃO
# ======================================================================

class TestDesativacao:
    def test_desativa_logicamente(self, client, db, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        assert r.status_code == 200
        assert r.json()["ativo"] is False and r.json()["id"] == str(t.id)
        db.expire_all()
        assert db.get(Tarefa, t.id) is not None
        assert db.get(Tarefa, t.id).ativo is False

    def test_desativar_e_idempotente(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        assert client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof)).status_code == 200
        r = client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        assert r.status_code == 200 and r.json()["ativo"] is False

    def test_desativada_some_de_hoje_e_do_futuro(self, client, cenario):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        assert _tarefas_do_dia(client, resp, est, HOJE) == []
        assert _tarefas_do_dia(client, resp, est, SEX) == []

    def test_desativada_some_de_hoje_mesmo_ja_concluida(self, client, cenario):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        client.post("/execucoes/concluir", headers=auth(resp), json={"tarefa_id": str(t.id)})
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        assert _tarefas_do_dia(client, resp, est, HOJE) == []

    def test_desativada_nunca_aparece_como_pendente_no_passado(self, client, cenario):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        # Segunda sem execução registrada: não aparece (não vira "pendente").
        assert _tarefas_do_dia(client, resp, est, SEG) == []

    def test_desativada_preserva_e_exibe_historico(self, client, db, cenario, fabrica):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        fabrica.execucao(t, SEG, StatusExecucao.concluida, resp)
        fabrica.execucao(t, date(2026, 12, 11), StatusExecucao.nao_realizada)
        antes = [(e.id, e.status) for e in _execucoes(db, t.id)]

        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))

        assert [(e.id, e.status) for e in _execucoes(db, t.id)] == antes
        itens = _tarefas_do_dia(client, resp, est, SEG)
        assert len(itens) == 1 and itens[0]["status"] == "concluida"
        itens = _tarefas_do_dia(client, resp, est, date(2026, 12, 11))
        assert len(itens) == 1 and itens[0]["status"] == "nao_realizada"

    def test_desativada_nao_pode_ser_concluida(self, client, db, cenario):
        t, prof, resp = cenario["tarefa"], cenario["professor"], cenario["responsavel"]
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        r = client.post("/execucoes/concluir", headers=auth(resp), json={"tarefa_id": str(t.id)})
        assert r.status_code == 400
        assert _execucoes(db, t.id) == []

    def test_job_ignora_tarefa_desativada(self, client, db, cenario, fabrica):
        t, prof, est = cenario["tarefa"], cenario["professor"], cenario["estudante"]
        ativa = fabrica.tarefa(est, prof, titulo="Ativa")
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))

        assert marcar_tarefas_nao_realizadas(SEG) == 1      # só a ativa
        assert _execucoes(db, t.id) == []                   # desativada intocada
        assert len(_execucoes(db, ativa.id)) == 1

    def test_editar_tarefa_desativada_mantem_inativa(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        r = client.patch(f"/tarefas/{t.id}", headers=auth(prof), json={"titulo": "Ajustada"})
        assert r.status_code == 200
        assert r.json()["titulo"] == "Ajustada" and r.json()["ativo"] is False


# ======================================================================
# REATIVAÇÃO
# ======================================================================

class TestReativacao:
    def test_reativa_com_mesmo_id_e_historico(self, client, db, cenario, fabrica):
        t, prof, resp, est = cenario["tarefa"], cenario["professor"], cenario["responsavel"], cenario["estudante"]
        e = fabrica.execucao(t, SEG, StatusExecucao.concluida, resp)
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))

        r = client.patch(f"/tarefas/{t.id}/reativar", headers=auth(prof))
        assert r.status_code == 200
        assert r.json()["ativo"] is True and r.json()["id"] == str(t.id)
        assert [x.id for x in _execucoes(db, t.id)] == [e.id]
        assert db.query(Tarefa).count() == 1

        itens = _tarefas_do_dia(client, resp, est, HOJE)
        assert len(itens) == 1 and itens[0]["status"] == "pendente"

    def test_reativada_volta_a_ser_processada_pelo_job_e_concluida(self, client, db, cenario):
        t, prof, resp = cenario["tarefa"], cenario["professor"], cenario["responsavel"]
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))
        assert marcar_tarefas_nao_realizadas(SEG) == 0
        client.patch(f"/tarefas/{t.id}/reativar", headers=auth(prof))
        assert client.post("/execucoes/concluir", headers=auth(resp),
                           json={"tarefa_id": str(t.id)}).status_code == 201
        assert marcar_tarefas_nao_realizadas(date(2026, 12, 18)) == 1

    def test_reativar_e_idempotente(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.patch(f"/tarefas/{t.id}/reativar", headers=auth(prof))
        assert r.status_code == 200 and r.json()["ativo"] is True


# ======================================================================
# CONSULTA PARA A TELA DE GESTÃO (professor)
# ======================================================================

class TestConsultaGestao:
    def test_lista_por_situacao(self, client, cenario, fabrica):
        t, prof, est = cenario["tarefa"], cenario["professor"], cenario["estudante"]
        outra = fabrica.tarefa(est, prof, titulo="Outra", horario_previsto=time(7, 0))
        client.patch(f"/tarefas/{t.id}/desativar", headers=auth(prof))

        def ids(situacao=None):
            params = {"estudante_id": str(est.id)}
            if situacao:
                params["situacao"] = situacao
            r = client.get("/tarefas", params=params, headers=auth(prof))
            assert r.status_code == 200, r.text
            return [x["id"] for x in r.json()]

        assert ids() == [str(outra.id), str(t.id)]          # padrão: todas, ativas primeiro
        assert ids("todas") == [str(outra.id), str(t.id)]
        assert ids("ativas") == [str(outra.id)]
        assert ids("inativas") == [str(t.id)]

    def test_lista_situacao_invalida_e_sem_estudante(self, client, cenario):
        prof, est = cenario["professor"], cenario["estudante"]
        assert client.get("/tarefas", params={"estudante_id": str(est.id), "situacao": "x"},
                          headers=auth(prof)).status_code == 422
        assert client.get("/tarefas", headers=auth(prof)).status_code == 422

    def test_obter_tarefa(self, client, cenario):
        t, prof = cenario["tarefa"], cenario["professor"]
        r = client.get(f"/tarefas/{t.id}", headers=auth(prof))
        assert r.status_code == 200 and r.json()["id"] == str(t.id)


# ======================================================================
# AUTORIZAÇÃO
# ======================================================================

OPERACOES = [
    ("patch", "/tarefas/{id}", {"titulo": "Hack"}),
    ("patch", "/tarefas/{id}/desativar", None),
    ("patch", "/tarefas/{id}/reativar", None),
    ("get", "/tarefas/{id}", None),
]


class TestAutorizacao:
    @pytest.mark.parametrize("metodo,rota,corpo", OPERACOES)
    def test_sem_token(self, client, cenario, metodo, rota, corpo):
        r = client.request(metodo, rota.format(id=cenario["tarefa"].id), json=corpo)
        assert r.status_code in (401, 403)

    @pytest.mark.parametrize("metodo,rota,corpo", OPERACOES)
    def test_token_invalido(self, client, cenario, metodo, rota, corpo):
        r = client.request(metodo, rota.format(id=cenario["tarefa"].id), json=corpo,
                           headers={"Authorization": "Bearer abc"})
        assert r.status_code == 401

    @pytest.mark.parametrize("papel", [PapelUsuario.responsavel, PapelUsuario.aluno, PapelUsuario.gestor])
    @pytest.mark.parametrize("metodo,rota,corpo", OPERACOES)
    def test_papeis_nao_professor_bloqueados_mesmo_vinculados(
        self, client, db, cenario, fabrica, papel, metodo, rota, corpo
    ):
        usuario = cenario["responsavel"] if papel == PapelUsuario.responsavel else fabrica.usuario(papel)
        if papel != PapelUsuario.responsavel:
            fabrica.vincular(usuario, cenario["estudante"])
        t = cenario["tarefa"]
        r = client.request(metodo, rota.format(id=t.id), json=corpo, headers=auth(usuario))
        assert r.status_code == 403
        db.expire_all()
        salvo = db.get(Tarefa, t.id)
        assert salvo.titulo == "Escovar os dentes" and salvo.ativo is True

    @pytest.mark.parametrize("metodo,rota,corpo", OPERACOES)
    def test_professor_sem_vinculo_bloqueado(self, client, db, cenario, fabrica, metodo, rota, corpo):
        intruso = fabrica.usuario(PapelUsuario.professor_aee, "Prof. Outro")
        t = cenario["tarefa"]
        r = client.request(metodo, rota.format(id=t.id), json=corpo, headers=auth(intruso))
        assert r.status_code == 403
        db.expire_all()
        assert db.get(Tarefa, t.id).titulo == "Escovar os dentes"

    def test_professor_com_vinculo_inativo_bloqueado(self, client, cenario, fabrica):
        ex = fabrica.usuario(PapelUsuario.professor_sala, "Prof. Ex")
        fabrica.vincular(ex, cenario["estudante"], ativo=False)
        r = client.patch(f"/tarefas/{cenario['tarefa'].id}/desativar", headers=auth(ex))
        assert r.status_code == 403

    def test_outro_professor_vinculado_pode_gerenciar(self, client, cenario, fabrica):
        aee = fabrica.usuario(PapelUsuario.professor_aee, "Prof. AEE")
        fabrica.vincular(aee, cenario["estudante"])
        t = cenario["tarefa"]
        assert client.patch(f"/tarefas/{t.id}", headers=auth(aee), json={"titulo": "AEE"}).status_code == 200
        assert client.patch(f"/tarefas/{t.id}/desativar", headers=auth(aee)).status_code == 200

    def test_listagem_bloqueada_sem_vinculo_e_para_responsavel(self, client, cenario, fabrica):
        est = cenario["estudante"]
        intruso = fabrica.usuario(PapelUsuario.professor_sala, "Prof. Outro")
        params = {"estudante_id": str(est.id)}
        assert client.get("/tarefas", params=params, headers=auth(intruso)).status_code == 403
        assert client.get("/tarefas", params=params, headers=auth(cenario["responsavel"])).status_code == 403

    @pytest.mark.parametrize("metodo,rota,corpo", OPERACOES)
    def test_tarefa_inexistente_404(self, client, cenario, metodo, rota, corpo):
        r = client.request(metodo, rota.format(id="11111111-1111-1111-1111-111111111111"),
                           json=corpo, headers=auth(cenario["professor"]))
        assert r.status_code == 404

    def test_id_malformado_422(self, client, cenario):
        r = client.patch("/tarefas/nao-e-uuid/desativar", headers=auth(cenario["professor"]))
        assert r.status_code == 422


# ======================================================================
# COMPATIBILIDADE COM O FLUTTER (contratos existentes)
# ======================================================================

class TestCompatibilidadeFlutter:
    CHAVES_TAREFA_DO_DIA = {
        "tarefa_id", "titulo", "descricao", "horario_previsto", "tipo", "status",
        "execucao_id", "concluido_em", "concluido_por_nome", "concluido_por_papel",
    }
    CHAVES_EXECUCAO = {"id", "tarefa_id", "data", "status", "concluido_em", "concluido_por_usuario_id"}
    CHAVES_TAREFA = {"id", "estudante_id", "titulo", "descricao", "horario_previsto",
                     "tipo", "dias_semana", "ativo"}

    def test_contrato_tarefas_do_dia_inalterado(self, client, cenario):
        resp, est = cenario["responsavel"], cenario["estudante"]
        itens = _tarefas_do_dia(client, resp, est, HOJE)
        assert len(itens) == 1
        assert set(itens[0]) == self.CHAVES_TAREFA_DO_DIA

    def test_tarefas_do_dia_sem_data_usa_hoje(self, client, cenario):
        resp, est = cenario["responsavel"], cenario["estudante"]
        r = client.get(f"/estudantes/{est.id}/tarefas-do-dia", headers=auth(resp))
        assert r.status_code == 200 and len(r.json()) == 1

    def test_tarefas_do_dia_sem_vinculo_continua_403(self, client, cenario, fabrica):
        estranho = fabrica.usuario(PapelUsuario.responsavel, "Estranho")
        r = client.get(f"/estudantes/{cenario['estudante'].id}/tarefas-do-dia", headers=auth(estranho))
        assert r.status_code == 403

    def test_contrato_concluir_inalterado(self, client, cenario):
        r = client.post("/execucoes/concluir", headers=auth(cenario["responsavel"]),
                        json={"tarefa_id": str(cenario["tarefa"].id)})
        assert r.status_code == 201
        assert set(r.json()) == self.CHAVES_EXECUCAO

    def test_contrato_criar_tarefa_inalterado(self, client, cenario):
        r = client.post("/tarefas", headers=auth(cenario["professor"]), json={
            "estudante_id": str(cenario["estudante"].id), "titulo": "Nova",
            "horario_previsto": "09:00", "dias_semana": ["seg"],
        })
        assert r.status_code == 201
        assert set(r.json()) == self.CHAVES_TAREFA and r.json()["ativo"] is True

    def test_tarefas_de_outro_estudante_nao_vazam(self, client, cenario, fabrica):
        prof, resp = cenario["professor"], cenario["responsavel"]
        outro = fabrica.estudante("Outro")
        fabrica.tarefa(outro, prof, titulo="De outro")
        itens = _tarefas_do_dia(client, resp, cenario["estudante"], HOJE)
        assert [i["titulo"] for i in itens] == ["Escovar os dentes"]
