# Exportacate — Backend

API REST do sistema de gestão de exportações de abacates (Flask + SQLAlchemy +
Flask-Migrate), empacotada com Poetry. A API é **multi-tenant** (isolamento por
organização) com **RBAC em três níveis** (plataforma, organização e fazenda) e
sessões revogáveis.

## Estrutura

```text
backend/
├── app/               # pacote Python da aplicação (importado como `app`)
│   ├── auth/          # núcleo de segurança: contexto, escopo de tenant, RBAC,
│   │                  # senhas, sessões e decorators de rota
│   ├── models/        # entidades SQLAlchemy (11 de domínio + 8 de identidade)
│   ├── services/      # regras de negócio (não conhecem HTTP)
│   ├── routes/        # blueprints HTTP (rotas finas)
│   ├── schemas/       # validação e normalização de payloads
│   ├── utils/         # paginação, ordenação e filtros (SQL reutilizável)
│   ├── serializers.py # conversão de modelos para JSON
│   ├── exceptions.py  # exceções de domínio → respostas HTTP padronizadas
│   ├── config.py      # classes de configuração (dev/prod/test)
│   ├── cli.py         # CLI de bootstrap (primeiros administradores)
│   └── seed.py        # seed de demonstração (idempotente)
├── migrations/        # migrations Alembic/Flask-Migrate
├── tests/             # testes Pytest (unitários, integração, API e segurança)
├── run.py             # ponto de entrada do servidor
└── pyproject.toml     # configuração do Poetry
```

> **Distribuição vs. módulo:** o nome da distribuição Python é
> `exportacate-backend`, mas o módulo importado pelo código é `app`
> (`from app import create_app`). O mapeamento entre os dois é declarado em
> `pyproject.toml` (`[tool.poetry] packages = [{ include = "app" }]`), de modo
> que `poetry install` empacota e instala o diretório correto.

## Arquitetura em camadas

```
HTTP (routes)  ->  schema (validação)  ->  service (regra de negócio)  ->  model (SQLAlchemy)
      ^                                                                              |
      +--------------------------- serializer (JSON) <---------------------------+
```

- **Routes**: leem o payload, delegam ao serviço e formatam a resposta. Sem SQL.
- **Schemas** (`app/schemas/validation.py`): validam e normalizam a entrada.
  Levantam `ValidationError` → HTTP 400.
- **Services** (`app/services/`): regras de negócio, transações e agregados.
  Não importam `flask.request` nem retornam `Response`.
- **Models** (`app/models/`): 11 entidades de domínio + 8 de identidade/tenancy
  (`organizacao`, `papel`, `usuario`, `usuario_organizacao`, `usuario_fazenda`,
  `usuario_plataforma`, `sessao`, `inspecao_atribuicao`) + `lote_embalagem` e
  `embarque_pedido`.
- **Serializers** (`app/serializers.py`): modelos → JSON, sem acesso ao banco.

### Envelope de resposta

```json
{ "data": { } }                                  // recurso único
{ "data": [ ], "meta": { "page": 1, "per_page": 20, "total": 0, "total_pages": 0 } }
{ "error": { "code": "VALIDATION_ERROR", "message": "...", "details": { } } }
```

Códigos: `VALIDATION_ERROR` (400), `UNAUTHORIZED` (401), `FORBIDDEN` (403),
`NOT_FOUND` (404), `CONFLICT` (409), `BUSINESS_RULE_ERROR` (422),
`INTERNAL_SERVER_ERROR` (500).

O contrato completo dos endpoints está em [`../docs/API.md`](../docs/API.md).

## Autenticação, RBAC e multi-tenancy

| Peça | Onde | Resumo |
|---|---|---|
| Senhas | `app/auth/senhas.py` | `scrypt` (werkzeug); hash SHA-256 dos tokens opacos |
| Sessões | `app/auth/sessoes.py` | Token opaco revogável; o banco guarda só o hash |
| Contexto | `app/auth/contexto.py` | `ContextoAcesso` em `ContextVar` (quem está, em qual tenant, com quais permissões) |
| Escopo | `app/auth/escopo.py` | Filtro automático de tenant (`with_loader_criteria`) + escopo de fazenda |
| Permissões | `app/auth/permissions.py` | Matriz papel → permissões (fonte de verdade, versionada em código) |
| HTTP | `app/auth/http.py` | Extração do token, resolução da organização ativa (`X-Organizacao-Id`) |
| Decorators | `app/auth/decorators.py` | `@autenticado` e `@requer_permissao(...)` |

Papéis: `ADMIN_PLATAFORMA`, `ADMIN_ORGANIZACAO`, `GERENTE`, `FUNCIONARIO`
(organização) e `GERENTE_FAZENDA`, `OPERADOR`, `INSPETOR` (fazenda).

Regras que valem para toda a API:

- Toda rota de negócio exige **sessão válida + organização ativa + permissão**.
- O payload **nunca** escolhe o tenant; `organizacao_id` é campo desconhecido
  (`400`). Recurso de outra organização responde `404` (não `403`).
- Um vínculo de fazenda concede **apenas** permissões de escopo FAZENDA — ele
  nunca amplia os poderes de organização.
- Só quem já é `ADMIN_ORGANIZACAO` (ou o admin da plataforma) concede
  `ADMIN_ORGANIZACAO`; o vínculo de administrador da **plataforma** só é criado
  pela CLI.
- A **senha é global** (tabela `usuario`): só o `ADMIN_ORGANIZACAO` (ou o admin
  da plataforma) redefine a senha de terceiros, e a redefinição é recusada
  (`409`) quando o usuário participa de outra organização.
- A **desativação é por organização**: desativar um usuário desliga apenas o
  vínculo (e as sessões) da organização ativa; o acesso dele nas outras
  organizações continua.
- A organização não pode ficar sem administrador ativo (`409`).
- Enquanto `deve_trocar_senha` estiver ativo, as rotas de negócio respondem
  `403` — só `/api/auth/me` e `/api/auth/senha` ficam disponíveis.

## CLI de bootstrap (primeiros administradores)

```bash
poetry run python -m app.cli admin-plataforma --email admin@exemplo.com --nome "Admin"
poetry run python -m app.cli admin-organizacao --email dono@exemplo.com --nome "Dono" \
    --organizacao exportacate-demo
poetry run python -m app.cli usuario-organizacao --email op@exemplo.com --nome "Operador" \
    --organizacao exportacate-demo --papel FUNCIONARIO
poetry run python -m app.cli organizacoes
```

**Não existe senha padrão**: sem `--senha`/`--interativo`, a CLI gera uma senha
aleatória e a exibe **uma única vez**. Todo usuário criado nasce com troca de
senha obrigatória (`--sem-troca-obrigatoria` desliga). As operações são
idempotentes.

## Instalação

> Requer **Poetry 2.0+** (o `pyproject.toml` usa a tabela PEP 621 `[project]` e a
> chave `package-mode`).

```bash
cd backend
poetry install
```

O `poetry install` cria/atualiza o ambiente virtual, instala as dependências e
instala o próprio backend em modo editável (o pacote `app` fica importável de
qualquer diretório dentro do ambiente).

## Variáveis de ambiente

Copie o exemplo e ajuste conforme o ambiente:

```bash
cp .env.example .env
```

| Variável | Obrigatória | Descrição |
|----------|-------------|-----------|
| `DATABASE_URL` | Não | URL do banco. Sem valor, usa SQLite local em `backend/instance/exportacate.db`. Produção: PostgreSQL (`postgresql://...`) |
| `SECRET_KEY` | Sim (produção) | Chave secreta da aplicação |
| `FLASK_ENV` | Não | `development` (padrão), `production` ou `testing` |
| `FRONTEND_URL` | Não | Origem(s) liberada(s) no CORS, separada por vírgula |
| `SQLALCHEMY_ECHO` | Não | Loga as queries SQL quando `true` |
| `PORT` | Não | Porta do servidor (padrão `5000`) |

> **Segurança:** `backend/.env` está no `.gitignore` e nunca deve ser
> versionado. O arquivo já presente na máquina aponta para um PostgreSQL
> remoto de desenvolvimento (Supabase): **não execute migrations, seed ou
> qualquer escrita destrutiva nesse banco sem aprovação humana explícita.**
> Para validar migrations localmente, sobrescreva a variável:
>
> ```powershell
> $env:DATABASE_URL='sqlite:///instance/migration_check.db'
> poetry run flask db upgrade
> ```

## Execução

```bash
poetry run python run.py     # servidor de desenvolvimento
```

A API responde em `http://localhost:5000` e o health check em
`http://localhost:5000/health`.

Todos os endpoints de negócio ficam sob o prefixo `/api`
(`/api/fazendas`, `/api/lotes`, `/api/embarques`, `/api/dashboard/resumo`, …).
O contrato completo (parâmetros, filtros, ordenações, payloads e regras) está
em [`../docs/API.md`](../docs/API.md).

## Migrations

```bash
poetry run flask db current   # revision aplicada no banco
poetry run flask db heads     # revisions disponíveis no repositório
poetry run flask db upgrade   # aplica as migrations
poetry run flask db downgrade # reverte (use apenas em ambiente descartável)
```

Regras: **nunca apague nem edite uma migration já versionada**; toda mudança de
schema vira uma nova revision com `upgrade()` e `downgrade()`.

Revisions do repositório:

| Revision | Conteúdo |
|---|---|
| `6625e26bd78c` | Schema inicial das 11 entidades e das 2 tabelas associativas |
| `b7d3f9c21a04` | Integridade: 15 CHECK constraints, `UNIQUE` em `pomar (fazenda_id, variedade)`, FKs `RESTRICT` nas tabelas de associação e 4 índices novos |
| `f3c8a1d27b40` | **Multi-tenancy e RBAC**: `organizacao_id` nas 13 tabelas de negócio, FKs compostas `(id, organizacao_id)`, tabelas de identidade (`organizacao`, `papel`, `usuario`, `usuario_organizacao`, `usuario_fazenda`, `usuario_plataforma`, `sessao`), entidade `inspecao_atribuicao`, backfill da organização "legado" e catálogo de papéis |
| `c4d5e6f7a8b9` | `UNIQUE (organizacao_id, tipo, numero)` em `documento_exportacao` — número de documento único **por organização** |

A revisão de schema (achados, decisões e riscos) está em
[`../docs/DB_REVIEW.md`](../docs/DB_REVIEW.md). As restrições espelham
exatamente as regras já validadas pela API, de modo que uma escrita feita
fora da API também é recusada pelo banco.

> **Validação executada em PostgreSQL 16 e em SQLite.** O ciclo completo
> (`upgrade` → `downgrade` → `upgrade`) foi executado nos dois motores, com
> `PRAGMA foreign_key_check` sem violações no SQLite e **0 divergências**
> entre o schema migrado e os models (`compare_metadata`) em ambos. No
> PostgreSQL, o caminho de DDL (recriação de tabela, remoção das FKs legadas,
> renomeação da PK) foi de fato executado — não apenas conferido por inspeção.
>
> Detalhe do PostgreSQL: `PRIMARY KEY (a, b)` e `UNIQUE (a, b)` sobre as
> **mesmas** colunas são materializados como **um único** índice (o `UNIQUE`
> absorve a PK). Por isso as tabelas associativas `lote_embalagem` e
> `embarque_pedido` **não** declaram `UNIQUE` redundante — a PK composta já
> garante a unicidade, e a duplicidade gerava *drift* entre models e schema.
>
> A validação usa um PostgreSQL **descartável** local; nenhum banco remoto ou
> de produção foi tocado.

## Seed de demonstração

```bash
poetry run python -m app.seed            # pede confirmação
poetry run python -m app.seed --yes      # sem confirmação (execução não interativa)
```

O seed é idempotente e nunca executa operações destrutivas. Em banco externo
(ex.: Supabase/PostgreSQL) ele exige a autorização explícita
`--allow-external --yes` — nunca use essa flag em bancos de produção sem
confirmação do responsável pelos dados.

Ele popula **1 organização** (tenant), o catálogo de papéis, 5 usuários com
vínculos de organização e de fazenda, 2 fazendas, 3 pomares, 4 funcionários,
5 lotes, 6 inspeções, 4 clientes, 3 pedidos, 2 embarques, 4 embalagens,
6 documentos, 3 pagamentos e as tabelas associativas.

**Nenhum usuário nasce com senha padrão**: as senhas são geradas
aleatoriamente e exibidas **uma única vez**, ao final da execução.

## Testes

```bash
poetry run pytest            # com relatório de cobertura
poetry run pytest --no-cov   # sem cobertura
```

Os testes usam `TestingConfig` (SQLite em memória) e **nunca** acessam o banco
remoto. O fixture `conftest.py` limpa todas as tabelas entre os testes;
`tests/factories.py` traz factories para as entidades de domínio e de
identidade.

Suíte atual: **457 testes** (451 executados + 6 ignorados quando o banco não
suporta `SELECT ... FOR UPDATE`). Ela cobre CRUD, filtros, paginação,
ordenação, sub-recursos e as regras de negócio (400/404/409/422), o dashboard,
a suíte de **segurança**: autenticação, RBAC, isolamento entre tenants, a CLI
de bootstrap, a regressão da revisão final de segurança, e a suíte de
**concorrência** (isolamento multiusuário com threads reais e barreiras).

| Arquivo de teste | Escopo |
|---|---|
| `tests/test_health.py` | health check e tratamento de erro |
| `tests/test_seed.py` | seed idempotente/transacional/não destrutivo |
| `tests/test_api_dashboard.py` | agregados do dashboard sobre dados reais |
| `tests/test_api_fazendas_pomares.py` | fazendas e pomares |
| `tests/test_api_lotes_inspecoes.py` | lotes de colheita e inspeções |
| `tests/test_api_atribuicoes.py` | atribuições de inspeção (ciclo de vida, permissões, responsáveis elegíveis) |
| `tests/test_api_clientes_pedidos.py` | clientes e pedidos |
| `tests/test_api_pagamentos_documentos.py` | pagamentos e documentos |
| `tests/test_api_embalagens.py` | embalagens e vínculo de lotes |
| `tests/test_api_embarques.py` | embarques, status e pedidos atendidos |
| `tests/test_api_funcionarios.py` | funcionários e cargos |
| `tests/test_api_erros.py` | envelope de erro padronizado (404, 405, 400, 415, 500) |
| `tests/test_auth.py` | login, logout, sessão, troca e recuperação de senha, `/auth/me` |
| `tests/test_rbac.py` | matriz papel → permissão, anti-escalação, escopo de fazenda |
| `tests/test_isolamento_tenant.py` | isolamento entre organizações (aplicação + FKs compostas) e vazamento de contexto |
| `tests/test_cli_bootstrap.py` | CLI de bootstrap (senha aleatória, idempotência, catálogo de papéis) |
| `tests/test_seguranca_revisao.py` | regressão da revisão final de segurança (senha global cross-tenant, desativação por organização, último admin, lockout do admin de plataforma, troca de senha obrigatória, e-mail exposto, produto cartesiano) |
| `tests/test_regressao_revisao.py` | regressão dos achados da 1ª revisão (transição de pagamento, carga despachada imutável, atraso canônico, URL segura, `valor_total` em `Decimal`) |
| `tests/test_regressao_revisao2.py` | regressão dos achados da 2ª revisão (imutabilidade da carga em todas as escritas, teto financeiro do pedido, pagamento quitado, filtro de atraso canônico, configuração resolvida na criação do app) |
| `tests/test_regressao_revisao3.py` | regressão dos achados da 3ª revisão (campos de sub-recurso recusados no `PUT`, inspeção em lote embalado, filtro canônico de atraso em pedidos, identidade do dashboard, lote embalado sem aumento de quantidade nem troca de origem) |
| `tests/test_concorrencia.py` | **concorrência e isolamento multiusuário**: cenários A–G (mesma organização, organizações diferentes, fazendas diferentes, alternância de contexto, sessões independentes, troca de organização e operações concorrentes) com **threads reais** sincronizadas por barreira |

### Testes de concorrência

A suíte de concorrência usa um banco **exclusivo** (nunca o banco remoto nem o
SQLite em memória, que compartilharia uma única transicação entre as threads):

```bash
# PostgreSQL (recomendado — reproduz MVCC, SELECT ... FOR UPDATE e escritas reais)
TEST_CONCURRENCY_DATABASE_URL="postgresql+psycopg://usuario@host:5432/exportacate_conc" \
  poetry run pytest tests/test_concorrencia.py -q --no-cov

# sem a variável: arquivo SQLite com journal_mode=WAL e busy_timeout
poetry run pytest tests/test_concorrencia.py -q --no-cov
```

Os 6 testes que dependem de **bloqueio de linha** (`SELECT ... FOR UPDATE`) são
ignorados automaticamente no SQLite — onde a cláusula é ignorada pelo próprio
banco — e executados no PostgreSQL.

## Qualidade

```bash
poetry run ruff check .       # lint (fonte da verdade de estilo)
poetry run black .            # formatação (line-length 100)
poetry run mypy app           # tipagem
```

`ruff` é a fonte da verdade de lint e `black` a de formatação (ambos
configurados em `pyproject.toml`; `ruff format` é um formater alternative e
pode divergir do `black` em construções específicas).
