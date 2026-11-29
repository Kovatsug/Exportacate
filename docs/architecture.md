# Arquitetura — Exportacate

## 1. Visão geral

O sistema segue uma arquitetura **cliente-servidor desacoplada**:

- **Frontend**: aplicação React/Next.js, responsável pela interface e consumo
  da API via requisições HTTP (cliente HTTP centralizado em `frontend/lib/api.ts`).
- **Backend**: API REST em Flask, organizada em camadas, responsável pelas
  regras de negócio e persistência dos dados.
- **Banco de dados**: relacional (PostgreSQL em produção, SQLite em
  desenvolvimento/testes), acessado via ORM (SQLAlchemy 2).

```
[ Next.js + React + Tailwind ]  <-- HTTP/JSON -->  [ Flask API ]  <-->  [ PostgreSQL / SQLite ]
        (Vercel)                                   (rotas / schemas / serviços / modelos)
```

## 2. Repositório de código

```text
exportacate/
├── backend/
│   ├── app/
│   │   ├── models/       # camada de modelos (SQLAlchemy)
│   │   ├── services/     # camada de serviços (regras de negócio)
│   │   ├── routes/       # camada de rotas (endpoints Flask)
│   │   ├── schemas/      # validação de entrada
│   │   ├── utils/        # paginação, ordenação, filtros
│   │   ├── serializers.py
│   │   ├── exceptions.py
│   │   ├── __init__.py
│   │   └── config.py
│   ├── migrations/       # Alembic / Flask-Migrate
│   ├── tests/            # Pytest (unitário, integração, API)
│   ├── pyproject.toml
│   └── run.py
├── frontend/
│   ├── app/              # páginas Next.js (App Router), grupo (app) = layout autenticado
│   ├── components/       # componentes reutilizáveis (ui/ e layout/)
│   ├── hooks/            # hooks de dados (useListagem, useOpcoes)
│   ├── lib/              # cliente HTTP, tipos e formatadores
│   ├── package.json
│   └── tailwind.config.js
├── docs/
│   ├── miniworld.md
│   ├── architecture.md
│   ├── API.md            # contrato REST canônico
│   ├── DB_REVIEW.md      # revisão de schema e constraints
│   └── DEVELOPMENT_PROGRESS.md
└── README.md
```

## 3. Backend

### 3.1 Camadas

| Camada | Pasta/arquivo | Responsabilidade | Proibições |
|---|---|---|---|
| HTTP | `app/routes/` | parsing do request, delegação, resposta JSON | SQL e regra de negócio |
| Validação | `app/schemas/` | tipos, faixas, formatos, campos obrigatórios | acesso ao banco |
| Domínio | `app/services/` | regras de negócio, transações, agregados | `flask.request`, `Response` |
| Persistência | `app/models/` | entidades SQLAlchemy e tabelas associativas | lógica de aplicação |
| Apresentação | `app/serializers.py` | modelo → JSON | acesso ao banco |

Fluxo de uma escrita:

```
POST /api/embalagens
  → route: json_body() + service.embalagem_service.criar()
  → service: valida lote aprovado, recalcula peso, db.session.commit()
  → serializer: serialize_embalagem(...)
  → route: criado(payload)
```

### 3.2 Erros

`app/exceptions.py` define as exceções de domínio. Um handler registered em
`create_app()` as converte no envelope `{"error": {...}}`:

| Exceção | HTTP | Uso |
|---|---|---|
| `ValidationError` | 400 | payload inválido (campo obrigatório, formato, valor fora da faixa) |
| `BadRequestError` | 400 | corpo JSON malformado (não interpretável) |
| `UnsupportedMediaTypeError` | 415 | `Content-Type` diferente de `application/json` |
| `NotFoundError` | 404 | recurso inexistente |
| `ConflictError` | 409 | unicidade / estado conflitante |
| `BusinessRuleError` | 422 | regra de negócio violada |
| `AuthenticationError` / `AuthorizationError` | 401 / 403 | preparado para a fase de autenticação |

Erros internos (exceções não tratadas, violações de integridade) viram 500/409
genéricos; o detalhe fica **apenas no log**, nunca na resposta.

### 3.3 Persistência

- 11 entidades com UUID (`String(36)`), `created_at`/`updated_at` e FKs com
  `ondelete` explícito (`RESTRICT` em todas, inclusive nas tabelas
  associativas: o histórico de rastreabilidade nunca é apagado em silêncio).
- Valores de domínio (`Numeric`) — nunca `float` para persistir pesos,
  quantidades ou dinheiro; as colunas são tipadas como `Mapped[Decimal]`.
- Enums como `Enum(..., native_enum=False, validate_strings=True)`, para
  portabilidade entre PostgreSQL e SQLite, com `CHECK` de domínio fechado em
  todas as colunas de enumeração.
- Integridade garantida também no banco: 15 `CHECK` constraints (positividade,
  faixas e domínio), `UNIQUE` na chave natural `pomar (fazenda_id, variedade)`
  e índices de apoio às consultas de listagem e do dashboard. As regras
  espelham exatamente as validações da API (revisão em `docs/DB_REVIEW.md`).
- Agregações de domínio centralizadas em `app/services/quantidades.py`
  (quantidade disponível, status de qualidade, quantidade atendida).
- Exclusões: só são permitidas quando não há dependências (o serviço responde
  `409 CONFLICT` caso contrário), preservando o histórico de exportação.

### 3.4 Convenções de API

- Prefixo único `/api` (blueprint `api_bp`), health check em `/health`.
- Envelope de sucesso: `{ "data": ... }`; coleções: `{ "data": [...], "meta": {...} }`.
- Envelope de erro: `{ "error": { "code", "message", "details" } }`.
- Todo endpoint de listagem aceita `page`, `per_page`, `sort`, `order` e os
  filtros específicos do recurso, e devolve `meta` com a paginação.
- As whitelists de ordenação e as regras de filtro estão documentadas em
  `docs/API.md` (fonte canônica do contrato).

### 3.5 Autenticação

Não implementada nesta entrega: o minimundo não define papéis de acesso ao
sistema. As medidas aplicadas são CORS com whitelist, validação de payload no
backend e `SECRET_KEY` obrigatória em produção. A decisão e o plano estão em
`docs/DEVELOPMENT_PROGRESS.md` (Fase 6).

### 3.6 Invariantes de domínio

Regras transversais, aplicadas nos serviços e garantidas também por testes de
regressão:

- **Carga despachada é imutável**: com o embarque fora de `PREPARACAO`, toda
  escrita da logística é recusada com `409` — campos do embarque, vínculo de
  pedidos, embalagens (e seus lotes) e documentos (criação, edição,
  transferência e exclusão).
- **Pagamento quitado é histórico**: em `PAGO`, `valor` e `data_vencimento` são
  imutáveis (`422`); `data_pagamento` continua ajustável, mas nunca pode ser
  futura (`400`) e só existe com status `PAGO`.
- **Teto financeiro revalidado**: o valor total do pedido é recalculado a cada
  edição; se um pagamento vinculado ultrapassar o novo total, a edição é
  recusada (`422`).
- **Critério canônico de atraso**: um pagamento está atrasado quando **não** é
  `PAGO` **e** sua `data_vencimento` já passou. O mesmo critério vale em
  `/api/pagamentos`, `/api/pedidos` (`status_pagamento`), nos serializers e no
  dashboard — assim `PENDENTE`/`ATRASADO`/`PAGO` são disjuntos e completos, e
  `total = pendentes + atrasados + pagos`.
- **Nada é ignorado em silêncio**: campos com sub-recurso próprio (`pedidos`,
  `lotes`, `embarque_id`, `pedido_id`) são recusados com `400` no `PUT` em vez de
  descartados.

O contrato completo está em `docs/API.md` (fonte canônica).

## 4. Frontend

- **Framework**: Next.js 14 (App Router) + React 18 + TypeScript estrito.
- **Estilização**: Tailwind CSS, paleta `primary` (verde).
- **Comunicação**: `frontend/lib/api.ts` é o **único** ponto de acesso HTTP
  (`apiGet`/`apiListar`/`apiPost`/`apiPut`/`apiDelete`), com timeout,
  `AbortController` e erro normalizado (`ApiError` com `code`, `message`,
  `details`). Nenhum componente chama `fetch` diretamente.
- **Tipagem**: `frontend/lib/types.ts` espelha o contrato de `docs/API.md`.
- **Páginas**: Dashboard, Fazendas, Pomares, Lotes, Inspeções, Embalagens,
  Embarques, Clientes, Pedidos, Documentos, Pagamentos, Funcionários.
- **Estados**: toda listagem tem estado de carregamento, vazio e de erro;
  formulários validam no cliente **e** no servidor (o backend é a fronteira de
  confiança).
- **Camadas de componentes**:
  - `components/ui/` — biblioteca interna (Button, Card, Badge, Form/DataTable,
    Pagination, Modal/ConfirmDialog, Toast, PageHeader, States);
  - `components/layout/AppShell.tsx` — casca de navegação (sidebar responsiva +
    header), aplicada pelo layout do grupo `(app)`;
  - `hooks/useListagem.ts` — estado de listagem paginada (filtros, ordenação e
    paginação **delegados ao servidor**); `hooks/useOpcoes.ts` — coleções
    curtas para `<select>`.

### 4.1 Fluxo de uma tela de listagem

```
Componente de página (client component)
  → useListagem<T>('/fazendas', { q })      # filtros + sort + order + page
  → lib/api.ts → apiListar<T>('/fazendas')  # GET /api/fazendas?page=1&...
  ← { data: [...], meta: { page, per_page, total, total_pages } }
  → DataTable + Pagination + estados (loading/empty/error)
```

A ordenação e a paginação são sempre resolvidas no banco (whitelist de campos
no backend); o frontend nunca reordena nem filtra a coleção recebida.

## 5. Hospedagem

- **Frontend**: Vercel, deploy automático a partir da branch `main`.
- **Backend + banco**: serviço persistente compatível com Flask (Render,
  Railway, Neon, Supabase…), com `DATABASE_URL` para PostgreSQL.
- **Variáveis de ambiente**: backend (`DATABASE_URL`, `SECRET_KEY`,
  `FRONTEND_URL`, `FLASK_ENV`); frontend (`NEXT_PUBLIC_API_URL`).

## 6. Dados de exemplo

O seed (`backend/app/seed.py`) popula um cenário coerente e **fictício** de
exportação: 2 fazendas, 3 pomares (Hass, Fortuna, Breda), 4 funcionários, 5
lotes, 6 inspeções (aprovadas e reprovadas), 4 clientes, 3 pedidos, 2
embarques, 4 embalagens, 6 documentos, 3 pagamentos e as tabelas associativas.

Características: idempotente, transacional (rollback em erro), não destrutivo,
executado **manualmente** (nunca no start do servidor) e bloqueado por padrão
em bancos externos (`--allow-external`).

```bash
cd backend
poetry run flask db upgrade        # migrations (obrigatório antes do seed)
poetry run python -m app.seed      # popula o cenário de demonstração
```
