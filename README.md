# 🥑 Exportacate

Sistema de gestão para exportação de abacates: controla o processo completo
desde a colheita na fazenda até o pagamento do pedido pelo cliente
importador no exterior.

Trabalho da disciplina de Desenvolvimento Web (AV6) — IFC.

## Documentação

- [Minimundo e entidades](docs/miniworld.md)
- [Arquitetura](docs/architecture.md)
- [Contrato da API REST](docs/API.md)
- [Progresso do desenvolvimento](docs/DEVELOPMENT_PROGRESS.md)
- [Revisão do banco de dados](docs/DB_REVIEW.md)

## Equipe

| Nome | Atuação no trabalho |
|------|----------------------|
| _Gustavo_ | _Mestre Programador com IA_ |
| _João Guilherme_ | _Acessor Criativo e Apoio_ |
| _Diogo_ | _Tester e Sugestões_ |

## Stack

- **Backend**: Python 3.11+, Flask, SQLAlchemy, PostgreSQL (Supabase) / SQLite (desenvolvimento), gerenciado com Poetry
- **Frontend**: React, Next.js 14, Tailwind CSS
- **Banco de dados em produção**: Supabase (PostgreSQL)
- **Hospedagem**: Vercel (frontend) + Render (backend)
- **Servidor WSGI**: Gunicorn (produção)

## Funcionalidades

| Módulo | Tela | O que faz |
|---|---|---|
| Dashboard | `/dashboard` | KPIs do ciclo exportador, produção por fazenda, embarques ativos, pedidos em aberto e pagamentos pendentes (dados reais do banco) |
| Produção | `/fazendas`, `/pomares`, `/lotes`, `/inspecoes` | Cadastro da origem, areas por pomar, quantidades colhidas e resultado da inspeção de qualidade |
| Logística | `/embalagens`, `/embarques`, `/documentos` | Embalagem de lotes **aprovados**, rastreabilidade, status do embarque e documentos de exportação |
| Comercial | `/clientes`, `/pedidos`, `/pagamentos` | Importadores, pedidos com saldo de atendimento e cobrança com atraso |
| Operação | `/funcionarios` | Inspetores e responsáveis por embarque, com histórico de atuação |

Backend com **78 rotas REST** (`/api/...`) sobre 11 entidades, com paginação,
filtros, ordenação validada e erros padronizados
(`{data, meta}` / `{error:{code,message,details}}`). Detalhes em
[`docs/API.md`](docs/API.md).

O schema do banco tem a integridade reforçada no próprio banco (15 `CHECK`
constraints, unicidade da chave natural `(fazenda_id, variedade)` de pomares e
`ON DELETE RESTRICT` nas tabelas de associação, para que o histórico de
rastreabilidade nunca seja apagado em silêncio). Detalhes em
[`docs/DB_REVIEW.md`](docs/DB_REVIEW.md).

## Configuração de Ambiente

### Variáveis de Ambiente Principais (Backend)

| Variável | Obrigatória | Descrição |
|----------|-------------|-----------|
| `FLASK_ENV` | Não | `development`, `production` ou `testing` (padrão: `development`) |
| `SECRET_KEY` | **Sim (produção)** | Chave secreta para sessões/JWT. Gere com: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | Não | URL do banco. Desenvolvimento: SQLite (padrão). Produção: PostgreSQL (`postgresql://user:pass@host:5432/db`) |
| `FRONTEND_URL` | Não | Origem(es) permitida(s) para CORS. Desenvolvimento: `http://localhost:3000` (padrão). Produção: domínio do frontend |
| `SQLALCHEMY_ECHO` | Não | Log de queries SQL (`true`/`false`, padrão: `false`) |
| `PORT` | Não | Porta do servidor (padrão: 5000) |

### Variáveis de Ambiente (Frontend)

| Variável | Obrigatória | Descrição |
|----------|-------------|-----------|
| `NEXT_PUBLIC_API_URL` | Sim | URL da API backend (ex.: `http://localhost:5000`) |

## Como rodar localmente

### Pré-requisitos

- Python 3.11+
- Node.js 18+
- Poetry (gerenciador de dependências do backend)
- PostgreSQL opcional (desenvolvimento usa SQLite por padrão)

### Backend

```bash
cd backend

# instalar dependências com Poetry (cria venv automaticamente)
poetry install

# configurar variáveis de ambiente (ver backend/.env.example)
cp .env.example .env
# edite .env conforme necessário

# ativar o ambiente virtual do Poetry
poetry shell

# criar o banco (usa SQLite local por padrão)
flask db upgrade

# (opcional) popular o banco com o cenário de demonstração
poetry run python -m app.seed

# iniciar o servidor
python run.py
# ou: poetry run python run.py
```

> **Nota:** O Poetry gerencia o ambiente virtual automaticamente. Use `poetry shell` para ativá-lo ou prefixe comandos com `poetry run` (ex.: `poetry run flask db upgrade`).

A API sobe por padrão em `http://localhost:5000`.

### Seed de demonstração

O script [`backend/app/seed.py`](backend/app/seed.py) popula o banco com um
cenário fictício e coerente de exportação de abacates: 2 fazendas, 3 pomares
(Hass, Fortuna e Breda), 4 funcionários, 5 lotes de colheita, 6 inspeções de
qualidade (aprovadas e reprovadas), 4 clientes importadores, 3 pedidos,
2 embarques, 4 embalagens, 6 documentos de exportação, 3 pagamentos (pagos e
pendentes) e os registros das tabelas associativas.

```bash
cd backend

# aplica as migrations (obrigatório antes do seed)
poetry run flask db upgrade

# popula o banco com o cenário de demonstração
poetry run python -m app.seed

# equivalente, sem pedir confirmação (banco local, útil em CI)
poetry run python -m app.seed --yes

# banco externo: exige uma autorização explícita e separada
poetry run python -m app.seed --allow-external --yes
```

Características do seed:

- **Idempotente e conflict-aware**: cada registro é procurado por chave natural
  antes de ser criado. Se o registro preexistente divergir do cenário, ou se a
  chave for ambígua, a execução é interrompida sem reutilizar o registro.
- **Não destrutivo**: não apaga, trunca ou recria tabelas e não altera
  migrations. Apenas faz `INSERT`.
- **Transacional**: `seed_data(session)` exige uma sessão limpa e assume a
  própria transação; todas as inserções são confirmadas juntas e, em caso de
  erro, tudo é revertido (`rollback`).
- **Explicitamente**: o seed **não** roda durante a inicialização do servidor.
- Ao final, exibe um resumo com a quantidade de registros criados e de
  registros que já existiam:

```text
Entidade                     Criados   Existentes
--------------------------------------------------
Fazenda                            2            0
Pomar                              3            0
...
TOTAL                             51            0
```

> **Atenção:** o seed usa a URL configurada em `DATABASE_URL` (ou o SQLite
> local, por padrão). Ao apontar para um banco externo (Supabase, produção),
> o script exibe a URI com a senha oculta e exige `--allow-external`. Em
> execução não interativa, use `--allow-external --yes`; `--yes` sozinho nunca
> autoriza a gravação em banco externo.

### Frontend

```bash
cd frontend
npm install

# configurar variável de ambiente apontando para o backend local
echo "NEXT_PUBLIC_API_URL=http://localhost:5000" > .env.local

npm run dev
```

O frontend sobe em `http://localhost:3000` e redireciona `/` para
`/dashboard`. Detalhes em [`frontend/README.md`](frontend/README.md).

### Executar Testes

**Backend** (326 testes, cobertura de 92%):

```bash
cd backend
poetry run pytest            # com cobertura
poetry run pytest --no-cov   # sem cobertura
```

**Frontend** (lint + tipos + build):

```bash
cd frontend
npm run lint
npm run typecheck
npm run build
```

## Deploy

### Backend (Produção)

- Hospedado no Render.
- Servidor WSGI executado com Gunicorn.
- Configure `SECRET_KEY` forte nas variáveis de ambiente.
- Configure `DATABASE_URL` para o PostgreSQL do Supabase.
- Configure `FRONTEND_URL` com a origem do frontend hospedado na Vercel.
- Configure `FLASK_ENV=production`, conforme a configuração da aplicação.
- O `poetry.lock` deve ser versionado para builds reprodutíveis.

### Frontend (Produção)
- Deploy automático via Vercel a partir da branch `main`
- Configure `NEXT_PUBLIC_API_URL` nas variáveis de ambiente do Vercel apontando para a URL do backend

## Links do projeto

- **Repositório**: https://github.com/Kovatsug/Exportacate
- **Sistema hospedado**: https://exportacate.vercel.app
- **API Backend**: https://exportacate.onrender.com

## Prints de execução local

As capturas de tela do sistema rodando localmente estão em
[`docs/screenshots`](docs/screenshots).
