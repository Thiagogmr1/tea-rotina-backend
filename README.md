# TEA Rotina — Backend

API REST do projeto **TEA Rotina**, plataforma de apoio à rotina escolar e familiar de estudantes com Transtorno do Espectro Autista (TEA) do 1º ao 9º ano.

O ecossistema TEA Rotina é composto por três repositórios independentes:

| Repositório | Stack | Público-alvo |
| --- | --- | --- |
| `tea-rotina-backend` *(este repositório)* | Python, FastAPI, SQLAlchemy, PostgreSQL | API central e agendamento |
| `tea-rotina-web` | Next.js (App Router), TypeScript, Tailwind CSS | Painel web para gestores e professores |
| `tea_rotina_app` | Flutter / Dart | Aplicativo para responsáveis e estudantes |

---

## Stack tecnológica

- **Linguagem:** Python 3.12+
- **Framework Web:** FastAPI + Uvicorn
- **ORM e Banco de Dados:** SQLAlchemy 2 + PostgreSQL (`psycopg2-binary`)
- **Validação e Configuração:** Pydantic v2 + `pydantic-settings`
- **Autenticação:** JWT (`python-jose`) + hash de senhas com bcrypt (`passlib`)
- **Agendamento de Tarefas:** APScheduler (`BackgroundScheduler`, fuso `America/Sao_Paulo`)
- **Testes:** `pytest` + `httpx` (`TestClient` do FastAPI)

---

## Estrutura do projeto

```text
tea-rotina-backend/
├── app/
│   ├── main.py              # Instância FastAPI, lifespan (scheduler), CORS e registro de routers
│   ├── config.py            # Carregamento de variáveis de ambiente (.env)
│   ├── database.py          # Engine SQLAlchemy, SessionLocal e dependência get_db
│   ├── security.py          # Hash/verificação de senhas e criação/decodificação de JWT
│   ├── dependencies.py      # Autenticação Bearer e controle de acesso por papel
│   ├── jobs.py              # Lógica do job de marcação de tarefas não realizadas
│   ├── scheduler.py         # Configuração do APScheduler (cron diário às 00:05)
│   ├── models/              # Modelos SQLAlchemy (PostgreSQL)
│   │   ├── usuario.py
│   │   ├── estudante.py
│   │   ├── vinculo.py
│   │   ├── codigo_vinculo.py
│   │   ├── tarefa.py
│   │   └── execucao.py
│   ├── schemas/             # Schemas Pydantic de entrada e saída
│   │   ├── usuario.py
│   │   ├── estudante.py
│   │   ├── vinculo.py
│   │   ├── tarefa.py
│   │   └── execucao.py
│   └── routers/             # Rotas HTTP agrupadas por domínio
│       ├── auth.py
│       ├── usuario.py
│       ├── estudante.py
│       ├── vinculo.py
│       ├── tarefa.py
│       └── execucao.py
├── tests/                   # Suíte de testes automatizados (banco PostgreSQL isolado)
│   ├── conftest.py
│   ├── test_tarefas_gestao.py
│   └── test_scheduler_job.py
├── pytest.ini
├── requirements.txt         # Dependências de produção
└── requirements-dev.txt     # Dependências de desenvolvimento e testes
```

---

## Regras de negócio principais

### Papéis e permissões

| Papel | Descrição | Permissões principais |
| --- | --- | --- |
| `gestor` | Coordenação / gestão escolar | Cadastra e lista equipe, lista todos os estudantes, vincula/desvincula professores a estudantes, cadastra estudantes e dispara o job manualmente |
| `professor_sala` | Professor de sala regular | Cadastra estudantes, cria, lista, edita, desativa e reativa tarefas de estudantes vinculados |
| `professor_aee` | Professor de AEE | Mesmas permissões de gestão de estudantes e tarefas que `professor_sala` |
| `responsavel` | Pai, mãe ou responsável legal | Cadastro público, vinculação via código de 6 caracteres, visualização da rotina diária e conclusão de tarefas |
| `aluno` | Estudante titular | Visualização da rotina diária e conclusão de tarefas |

### Códigos de vínculo

- Ao cadastrar um estudante (`POST /estudantes`), o sistema vincula automaticamente o criador e gera um código alfanumérico de 6 caracteres (`secrets`).
- O código é de **uso único** e tem validade de **7 dias**.
- O responsável informa esse código em `POST /vinculos/usar-codigo` para ter acesso ao estudante no aplicativo.

### Ciclo de vida das tarefas e execuções

- **Execuções sob demanda:** registros na tabela `execucoes` não são pré-gerados para datas futuras. Uma execução só é gravada quando concluída (`concluida`) ou quando o job automático marca uma tarefa esquecida como `nao_realizada`.
- **Conclusão no próprio dia:** tarefas só podem ser concluídas na data atual (fuso `America/Sao_Paulo`) e apenas se o dia da semana atual estiver em `dias_semana` e a tarefa estiver ativa.
- **Edição in-place:** `PATCH /tarefas/{tarefa_id}` altera o próprio registro sem recriar a tarefa, preservando integralmente o histórico de execuções anteriores.
- **Desativação lógica (soft delete):** `PATCH /tarefas/{tarefa_id}/desativar` define `ativo = false` sem remover o registro nem suas execuções. Tarefas inativas somem da agenda de hoje e do futuro, não podem ser concluídas e são ignoradas pelo job automático, mas continuam visíveis no histórico de datas passadas onde houve execução.
- **Reativação:** `PATCH /tarefas/{tarefa_id}/reativar` restaura `ativo = true` mantendo o mesmo `id` e todo o histórico.

---

## Modelo de dados (PostgreSQL)

As seis tabelas principais do banco são:

- `usuarios` — contas da equipe escolar, responsáveis e alunos.
- `estudantes` — cadastro dos estudantes atendidos.
- `vinculos` — relação `N:N` entre usuários e estudantes (`UNIQUE(usuario_id, estudante_id)`), com desativação lógica (`ativo`).
- `codigos_vinculo` — códigos únicos de 6 caracteres com expiração e controle de uso.
- `tarefas` — rotina programada por estudante (`dias_semana` como `VARCHAR[]`, `horario_previsto`, `tipo` e `ativo`).
- `execucoes` — histórico diário de cumprimento (`UNIQUE(tarefa_id, data)`).

Os modelos utilizam tipos `ENUM` nativos do PostgreSQL (`create_type=False`):

- `papel_usuario`: `professor_sala`, `professor_aee`, `gestor`, `responsavel`, `aluno`
- `tipo_vinculo_enum`: `professor_sala`, `professor_aee`, `gestor`, `responsavel`, `aluno_titular`
- `tipo_tarefa_enum`: `rotina_casa`, `dever`
- `status_execucao_enum`: `pendente`, `concluida`, `nao_realizada`

---

## Configuração local

### Pré-requisitos

- Python 3.12 ou superior
- PostgreSQL 15+ em execução

### 1. Criar e ativar o ambiente virtual

```bash
python -m venv venv
```

- **Windows (PowerShell):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  ```
- **Linux / macOS:**
  ```bash
  source venv/bin/activate
  ```

### 2. Instalar dependências

```bash
pip install -r requirements.txt
```

Para rodar também a suíte de testes:

```bash
pip install -r requirements-dev.txt
```

### 3. Configurar variáveis de ambiente

Crie um arquivo `.env` na raiz do projeto com as variáveis abaixo:

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=tea_rotina
DB_USER=postgres
DB_PASSWORD=sua_senha_aqui

JWT_SECRET_KEY=uma_chave_secreta_forte_e_aleatoria
JWT_EXPIRE_MINUTES=1440

# CORS (usado em chamadas feitas diretamente do navegador, como Flutter Web)
CORS_ORIGINS=
CORS_ALLOW_LOCALHOST=true
```

> Em produção, defina `CORS_ALLOW_LOCALHOST=false` e informe as origens permitidas em `CORS_ORIGINS` separadas por vírgula (ex.: `https://painel.exemplo.com,https://app.exemplo.com`).

### 4. Executar a API

```bash
uvicorn app.main:app --reload
```

A API ficará disponível em `http://localhost:8000`:

- **Health check:** `http://localhost:8000/`
- **Documentação interativa (Swagger UI):** `http://localhost:8000/docs`
- **Documentação alternativa (ReDoc):** `http://localhost:8000/redoc`

---

## Job agendado (APScheduler)

Ao iniciar a aplicação (`lifespan` em `app/main.py`), o `BackgroundScheduler` registra o job `marcar_nao_realizadas`:

- **Agendamento:** todos os dias às **00:05** no fuso `America/Sao_Paulo`.
- **Comportamento:** busca tarefas com `ativo = true` programadas para o dia da semana anterior e cria uma execução com status `nao_realizada` para aquelas que não tiveram conclusão registrada.
- **Idempotência:** nunca sobrescreve execuções `concluida` e não cria duplicatas caso executado novamente para a mesma data.
- **Execução manual:** gestores podem acionar o job sob demanda via `POST /execucoes/rodar-job-nao-realizadas?data=YYYY-MM-DD`.

---

## Referência de endpoints

Todos os endpoints protegidos exigem o header `Authorization: Bearer <access_token>`.

### Saúde da API

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `GET` | `/` | Público | Health check da API |

### Autenticação (`/auth`)

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `POST` | `/auth/login` | Público | Autentica por telefone e senha e retorna JWT + dados do usuário |

### Usuários (`/usuarios`)

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `POST` | `/usuarios` | Público | Cadastro público de responsável (papel fixo `responsavel`) |
| `POST` | `/usuarios/equipe` | `gestor` | Cadastra membro da equipe (`professor_sala`, `professor_aee` ou `gestor`) |
| `GET` | `/usuarios/equipe` | `gestor` | Lista professores e gestores cadastrados |

### Estudantes (`/estudantes`)

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `POST` | `/estudantes` | `professor_sala`, `professor_aee`, `gestor` | Cadastra estudante, cria vínculo com o autor e gera código de vínculo (7 dias) |
| `GET` | `/estudantes` | `gestor` | Lista todos os estudantes |
| `GET` | `/estudantes/meus` | Autenticado | Lista estudantes com vínculo ativo do usuário logado |

### Vínculos (`/vinculos`)

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `POST` | `/vinculos/usar-codigo` | `responsavel` | Vincula o responsável ao estudante usando o código de 6 caracteres |
| `POST` | `/vinculos/equipe` | `gestor` | Vincula (ou reativa vínculo de) professor/gestor a um estudante |
| `GET` | `/vinculos/equipe/{usuario_id}` | `gestor` | Lista estudantes vinculados a um membro da equipe |
| `DELETE` | `/vinculos/equipe/{usuario_id}/{estudante_id}` | `gestor` | Desativa o vínculo de um membro da equipe com o estudante |

### Tarefas (`/tarefas`)

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `POST` | `/tarefas` | `professor_sala`, `professor_aee` | Cria uma nova tarefa para um estudante |
| `GET` | `/tarefas` | `professor_sala`, `professor_aee` *(vinculado)* | Lista tarefas de um estudante (`?estudante_id=<uuid>&situacao=ativas\|inativas\|todas`) |
| `GET` | `/tarefas/{tarefa_id}` | `professor_sala`, `professor_aee` *(vinculado)* | Retorna os detalhes de uma tarefa |
| `PATCH` | `/tarefas/{tarefa_id}` | `professor_sala`, `professor_aee` *(vinculado)* | Edição parcial (`titulo`, `descricao`, `horario_previsto`, `dias_semana`, `tipo`) |
| `PATCH` | `/tarefas/{tarefa_id}/desativar` | `professor_sala`, `professor_aee` *(vinculado)* | Desativa logicamente a tarefa (`ativo = false`, idempotente) |
| `PATCH` | `/tarefas/{tarefa_id}/reativar` | `professor_sala`, `professor_aee` *(vinculado)* | Reativa a tarefa (`ativo = true`, idempotente) |

### Execuções

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| `GET` | `/estudantes/{estudante_id}/tarefas-do-dia` | Autenticado *(vinculado)* | Lista as tarefas do dia (`?data=YYYY-MM-DD`, padrão hoje) com status e autoria da conclusão |
| `POST` | `/execucoes/concluir` | `responsavel`, `aluno` *(vinculado)* | Conclui uma tarefa ativa programada para o dia atual |
| `POST` | `/execucoes/rodar-job-nao-realizadas` | `gestor` | Executa manualmente o job de marcação de tarefas não realizadas (`?data=YYYY-MM-DD`) |

---

## Testes automatizados

A suíte de testes utiliza um banco PostgreSQL separado (**`tea_rotina_test`**, ou o nome definido em `TEST_DB_NAME`, que obrigatoriamente deve terminar com `_test`). O banco é criado e recriado automaticamente no mesmo servidor configurado no `.env`, sem tocar no banco de desenvolvimento.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Para saída detalhada:

```bash
python -m pytest -v
```
