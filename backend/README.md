# Exportacate — Backend

API REST do sistema de gestão de exportações de abacates (Flask + SQLAlchemy +
Flask-Migrate), empacotada com Poetry.

## Estrutura

```text
backend/
├── app/               # pacote Python da aplicação (importado como `app`)
│   ├── models/        # entidades SQLAlchemy (11) + tabelas associativas
│   ├── services/      # regras de negócio (não conhecem HTTP)
│   ├── routes/        # blueprints HTTP (rotas finas)
│   ├── schemas/       # validação e normalização de payloads
│   ├── utils/         # paginação, ordenação e filtros (SQL reutilizável)
│   ├── serializers.py # conversão de modelos para JSON
│   ├── exceptions.py  # exceções de domínio → respostas HTTP padronizadas
│   ├── config.py      # classes de configuração (dev/prod/test)
│   └── seed.py        # seed de demonstração (idempotente)
├── migrations/        # migrations Alembic/Flask-Migrate
├── tests/             # testes Pytest (unitários, integração e API)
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
- **Models** (`app/models/`): 11 entidades + `lote_embalagem` e `embarque_pedido`.
- **Serializers** (`app/serializers.py`): modelos → JSON, sem acesso ao banco.

### Envelope de resposta

```json
{ "data": { } }                                  // recurso único
{ "data": [ ], "meta": { "page": 1, "per_page": 20, "total": 0, "total_pages": 0 } }
{ "error": { "code": "VALIDATION_ERROR", "message": "...", "details": { } } }
```

Códigos: `VALIDATION_ERROR` (400), `NOT_FOUND` (404), `CONFLICT` (409),
`BUSINESS_RULE_ERROR` (422), `INTERNAL_SERVER_ERROR` (500).

O contrato completo dos endpoints está em [`../docs/API.md`](../docs/API.md).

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

A revisão de schema (achados, decisões e riscos) está em
[`../docs/DB_REVIEW.md`](../docs/DB_REVIEW.md). As restrições espelham
exatamente as regras já validadas pela API, de modo que uma escrita feita
fora da API também é recusada pelo banco.

> A revisão foi validada em SQLite (`upgrade` → `downgrade` → `upgrade`, sem
> divergência entre banco e models). A validação em PostgreSQL continua
> pendente de aprovação humana para usar um banco descartável.

## Seed de demonstração

```bash
poetry run python -m app.seed            # pede confirmação
poetry run python -m app.seed --yes      # sem confirmação (execução não interativa)
```

O seed é idempotente e nunca executa operações destrutivas. Em banco externo
(ex.: Supabase/PostgreSQL) ele exige a autorização explícita
`--allow-external --yes` — nunca use essa flag em bancos de produção sem
confirmação do responsável pelos dados.

## Testes

```bash
poetry run pytest            # com relatório de cobertura
poetry run pytest --no-cov   # sem cobertura
```

Os testes usam `TestingConfig` (SQLite em memória) e **nunca** acessam o banco
remoto. O fixture `conftest.py` limpa todas as tabelas entre os testes;
`tests/factories.py` traz factories para as 11 entidades.

Cobertura atual: **326 testes**, cobertura total de **92%** (todas as rotas em
100%). A suíte cobre CRUD, filtros, paginação, ordenação, sub-recursos e as
regras de negócio (400/404/409/422) das 11 entidades, além do dashboard.

| Arquivo de teste | Escopo |
|---|---|
| `tests/test_health.py` | health check e tratamento de erro |
| `tests/test_seed.py` | seed idempotente/transacional/não destrutivo |
| `tests/test_api_dashboard.py` | agregados do dashboard sobre dados reais |
| `tests/test_api_fazendas_pomares.py` | fazendas e pomares |
| `tests/test_api_lotes_inspecoes.py` | lotes de colheita e inspeções |
| `tests/test_api_clientes_pedidos.py` | clientes e pedidos |
| `tests/test_api_pagamentos_documentos.py` | pagamentos e documentos |
| `tests/test_api_embalagens.py` | embalagens e vínculo de lotes |
| `tests/test_api_embarques.py` | embarques, status e pedidos atendidos |
| `tests/test_api_funcionarios.py` | funcionários e cargos |
| `tests/test_api_erros.py` | envelope de erro padronizado (404, 405, 400, 415, 500) |
| `tests/test_regressao_revisao.py` | regressão dos achados da 1ª revisão (transição de pagamento, carga despachada imutável, atraso canônico, URL segura, `valor_total` em `Decimal`) |
| `tests/test_regressao_revisao2.py` | regressão dos achados da 2ª revisão (imutabilidade da carga em todas as escritas, teto financeiro do pedido, pagamento quitado, filtro de atraso canônico, configuração resolvida na criação do app) |
| `tests/test_regressao_revisao3.py` | regressão dos achados da 3ª revisão (campos de sub-recurso recusados no `PUT`, inspeção em lote embalado, filtro canônico de atraso em pedidos, identidade do dashboard, lote embalado sem aumento de quantidade nem troca de origem) |

## Qualidade

```bash
poetry run ruff check .       # lint (fonte da verdade de estilo)
poetry run black .            # formatação (line-length 100)
poetry run mypy app           # tipagem
```

`ruff` é a fonte da verdade de lint e `black` a de formatação (ambos
configurados em `pyproject.toml`; `ruff format` é um formater alternative e
pode divergir do `black` em construções específicas).
