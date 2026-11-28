# Exportacate — Backend

API REST do sistema de gestão de exportações de abacates (Flask + SQLAlchemy +
Flask-Migrate), empacotada com Poetry.

## Estrutura

```text
backend/
├── app/               # pacote Python da aplicação (importado como `app`)
│   ├── models/        # entidades SQLAlchemy
│   ├── routes/        # blueprints HTTP
│   ├── services/      # regras de negócio
│   ├── config.py      # classes de configuração (dev/prod/test)
│   └── seed.py        # seed de demonstração (idempotente)
├── migrations/        # migrations Alembic/Flask-Migrate
├── tests/             # testes Pytest
├── run.py             # ponto de entrada do servidor
└── pyproject.toml     # configuração do Poetry
```

> **Distribuição vs. módulo:** o nome da distribuição Python é
> `exportacate-backend`, mas o módulo importado pelo código é `app`
> (`from app import create_app`). O mapeamento entre os dois é declarado em
> `pyproject.toml` (`[tool.poetry] packages = [{ include = "app" }]`), de modo
> que `poetry install` empacota e instala o diretório correto.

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

## Execução

```bash
poetry run python run.py     # servidor de desenvolvimento
```

## Migrations

```bash
poetry run flask db current   # revision aplicada no banco
poetry run flask db heads     # revisions disponíveis no repositório
poetry run flask db upgrade   # aplica as migrations
```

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

## Qualidade

```bash
poetry run ruff check .
poetry run ruff format .
poetry run black .
poetry run mypy app
```
