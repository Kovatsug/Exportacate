# Arquitetura — Exportacate

## 1. Visão geral

O sistema segue uma arquitetura **cliente-servidor desacoplada**, com
**multi-tenancy** e **controle de acesso em três níveis**:

- **Frontend**: aplicação Next.js 14 (App Router), responsável pela interface.
  Fala com a API através de um **BFF** (Route Handler) que guarda o token de
  sessão em cookie `HttpOnly` — o JavaScript do navegador nunca vê o token.
- **Backend**: API REST em Flask, organizada em camadas, responsável pela
  autenticação, pelas regras de negócio, pelo RBAC e pela persistência.
- **Banco de dados**: relacional (PostgreSQL em produção, SQLite em
  desenvolvimento/testes), acessado via ORM (SQLAlchemy 2), com
  `organizacao_id` em **todas** as tabelas de negócio e chaves estrangeiras
  **compostas** que recusam vínculos entre organizações diferentes.

```
[ Next.js 14 + React 18 ]  --cookie HttpOnly-->  [ BFF /api/[...path] ]  --Bearer-->  [ Flask API ]  -->  [ PostgreSQL / SQLite ]
        (Vercel)                                        (Route Handler)                    (rotas / auth / serviços / modelos)
```

O frontend **nunca** fala diretamente com o backend a partir do navegador: o
BFF é o único cliente do `Authorization: Bearer`.

## 2. Repositório de código

```text
exportacate/
├── backend/
│   ├── app/
│   │   ├── auth/         # núcleo de segurança: contexto, escopo, RBAC, senhas, sessões
│   │   ├── models/       # camada de modelos (SQLAlchemy) — 11 entidades + 8 de identidade
│   │   ├── services/     # camada de serviços (regras de negócio)
│   │   ├── routes/       # camada de rotas (endpoints Flask)
│   │   ├── schemas/      # validação de entrada
│   │   ├── utils/        # paginação, ordenação, filtros
│   │   ├── serializers.py
│   │   ├── exceptions.py
│   │   ├── cli.py        # CLI de bootstrap (primeiros administradores)
│   │   ├── __init__.py
│   │   └── config.py
│   ├── migrations/       # Alembic / Flask-Migrate
│   ├── tests/            # Pytest (unitário, integração, API, segurança)
│   ├── pyproject.toml
│   └── run.py
├── frontend/
│   ├── app/
│   │   ├── api/[...path]/route.ts   # BFF (proxy para o backend)
│   │   ├── (app)/                    # grupo das telas autenticadas
│   │   ├── (auth)/                   # grupo público (recuperação de senha)
│   │   └── login/                    # tela de entrada
│   ├── components/       # componentes reutilizáveis (ui/ e layout/)
│   ├── contexts/         # AuthContext (sessão, permissões, organização ativa)
│   ├── hooks/            # hooks de dados (useListagem, useOpcoes, useAuth)
│   ├── lib/              # cliente HTTP, permissões, tipos e formatadores
│   ├── middleware.ts     # proteção de rotas por cookie de sessão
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
| Segurança | `app/auth/` | contexto de acesso, escopo de tenant, RBAC, senhas e sessões | regra de negócio do domínio |
| Validação | `app/schemas/` | tipos, faixas, formatos, campos obrigatórios | acesso ao banco |
| Domínio | `app/services/` | regras de negócio, transações, agregados | `flask.request`, `Response` |
| Persistência | `app/models/` | entidades SQLAlchemy e tabelas associativas | lógica de aplicação |
| Apresentação | `app/serializers.py` | modelo → JSON | acesso ao banco |

Fluxo de uma escrita:

```
POST /api/embalagens
  → route: json_body() + @requer_permissao("embalagens:gerenciar") + service.criar()
  → service: escopo do tenant, valida lote aprovado, recalcula peso, commit()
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
| `NotFoundError` | 404 | recurso inexistente **ou fora do escopo do tenant** |
| `ConflictError` | 409 | unicidade / estado conflitante |
| `BusinessRuleError` | 422 | regra de negócio violada |
| `AuthenticationError` | 401 | sessão ausente, inválida ou expirada |
| `AuthorizationError` | 403 | permissão insuficiente, tenant inválido ou autoelevação |

Erros internos (exceções não tratadas, violações de integridade) viram 500/409
genéricos; o detalhe fica **apenas no log**, nunca na resposta.

### 3.3 Persistência

- 11 entidades de domínio + 8 entidades de identidade/tenancy
  (`organizacao`, `papel`, `usuario`, `usuario_organizacao`, `usuario_fazenda`,
  `usuario_plataforma`, `sessao`, `inspecao_atribuicao`), todas com UUID
  (`String(36)`), `created_at`/`updated_at` e FKs com `ondelete` explícito
  (`RESTRICT` em todas, inclusive nas tabelas associativas: o histórico de
  rastreabilidade nunca é apagado em silêncio).
- **Desnormalização do tenant**: toda tabela de negócio tem `organizacao_id`
  (FK para `organizacao`), o que permite filtrar por tenant em qualquer
  consulta sem junções.
- **FKs compostas**: todo relacionamento pai→filho dentro do mesmo tenant usa
  `(pai_id, organizacao_id) → pai(id, organizacao_id)`. O banco passa a
  **recusar** (não apenas a aplicação) qualquer vínculo entre organizações
  diferentes — é a segunda camada do isolamento.
- Valores de domínio (`Numeric`) — nunca `float` para persistir pesos,
  quantidades ou dinheiro; as colunas são tipadas como `Mapped[Decimal]`.
- Enums como `Enum(..., native_enum=False, validate_strings=True)`, para
  portabilidade entre PostgreSQL e SQLite, com `CHECK` de domínio fechado em
  todas as colunas de enumeração.
- Integridade garantida também no banco: `CHECK` constraints (positividade,
  faixas e domínio), `UNIQUE` por tenant na chave natural
  (`pomar (fazenda_id, variedade)`) e índices de apoio às consultas de listagem
  e do dashboard. As regras espelham exatamente as validações da API (revisão
  em `docs/DB_REVIEW.md`).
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

### 3.5 Autenticação e sessões (BFF)

A autenticação é feita por **token opaco revogável**, e não por JWT:

| Peça | Arquivo | Responsabilidade |
|---|---|---|
| Hash de senha | `app/auth/senhas.py` | `scrypt` (werkzeug) para senhas; SHA-256 para tokens opacos |
| Sessões | `app/auth/sessoes.py` | emissão, validação, renovação e revogação |
| Contexto | `app/auth/contexto.py` | `ContextoAcesso` em um `ContextVar` (quem está asking, em qual tenant, com quais permissões) |
| HTTP | `app/auth/http.py` | extração do token (`Bearer` ou cookie), resolução da organização ativa |
| Decorators | `app/auth/decorators.py` | `@autenticado` e `@requer_permissao(...)` |

Fluxo de login:

```
Browser ──POST /api/auth/login (via BFF)──> Flask
        <── { data: { token, usuario } } ──  (o BFF grava o cookie HttpOnly)
Browser ──GET /api/fazendas──> BFF ──Authorization: Bearer <cookie>──> Flask
```

- O token **opaco** (32 bytes aleatórios) é devolvido **uma única vez**, no
  login. O banco guarda apenas o hash SHA-256 → revogação imediata (logout,
  desativação do usuário, troca de senha), ao contrário de um JWT
  autocontido.
- O backend mantém o contrato REST puro (`Authorization: Bearer`), sem
  dependência de Supabase/JWT; o cookie `HttpOnly` é responsabilidade do BFF.
- O cookie de sessão (`exportacate_sessao`) é `HttpOnly`, `SameSite=Lax`,
  `Secure` em produção e com validade de 12 h (renovável por atividade, teto
  absoluto de 7 dias).
- O **contexto de acesso é limpo a cada requisição** (`before_request` chama
  `limpar_contexto()` antes de `carregar_contexto()`): sem isso, uma requisição
  anônima herdaria o contexto da requisição anterior — o que acontece quando
  várias requisições compartilham o mesmo contexto de aplicação (CLI, jobs,
  testes).
- Login nunca revela se o e-mail existe: e-mail inexistente, senha errada e
  conta inativa produzem a **mesma** resposta (`401`, “E-mail ou senha
  invalidos.”). A comparação do e-mail é feita com `lower()`: o e-mail é
  único **sem distinção de caixa**.
- A sessão registra a **organização com que está sendo usada**
  (`sessao.organizacao_ativa_id`, atualizado quando o header
  `X-Organizacao-Id` muda). É o que permite revogar apenas as sessões de um
  tenant: um usuário que participa de várias organizações continua usando as
  demais.
- A **senha é uma credencial global** (tabela `usuario`): a mesma senha vale
  em todas as organizações do usuário. Por isso (a) só o `ADMIN_ORGANIZACAO`
  (ou o administrador da plataforma) redefine a senha de terceiros, e (b) a
  redefinição é recusada quando o usuário participa de outra organização — a
  credencial não pode ser isolada por tenant.
- A **desativação é por organização**: `DELETE /api/usuarios/<id>` desativa o
  vínculo (e os vínculos de fazenda) na organização ativa e revoga apenas as
  sessões dela. O flag global `usuario.ativo` só é desligado quando o usuário
  não participa de nenhuma outra organização.
- Enquanto `deve_trocar_senha` estiver ativo, as rotas de **negócio**
  respondem `403` (`details.deve_trocar_senha = true`): só `GET /api/auth/me`
  e `POST /api/auth/senha` ficam disponíveis.
- Recuperação de senha responde sempre a mesma coisa; o token de recuperação
  só volta na resposta quando a flag `EXPOR_TOKEN_RECUPERACAO` está ligada
  (apenas em `TestingConfig` e desenvolvimento).

### 3.6 Multi-tenancy: contexto e escopo

O isolamento entre organizações é aplicado em **duas** camadas.

**Camada 1 — aplicação** (`app/auth/escopo.py`):

- `aplicar_escopo_organizacao()` adiciona `organizacao_id == <tenant ativo>`;
- `aplicar_escopo_fazenda()` restringe às fazendas autorizadas (quando o
  usuário não tem alcance total);
- `BaseService.base_query()` / `escopo()` / `get_or_404()` aplicam o escopo
  **por padrão** — um serviço novo nasce isolado;
- um filtro automático (`do_orm_execute` + `with_loader_criteria`) acts como
  defesa em profundidade: mesmo que um serviço esqueça de filtrar, o ORM não
  devolve registros de outra organização nem de fazendas não autorizadas.

> **Detalhe crítico:** o tenant é capturado por **fechamento** (closure), e
> não como argumento padrão de uma lambda. Com argumento padrão o SQLAlchemy
> não inclui o valor no *cache key* e reutiliza o SQL compilado de outro
> tenant — o que faria a consulta rodar com o `organizacao_id` de outra
> organização (vazamento de dados entre tenants). Pelo mesmo motivo, o
> critério usa a **classe** do modelo capturada por fechamento (o ORM entrega
> um *proxy* ao critério, e comparações de identidade falhariam).

> **Detalhe crítico 2:** o id da organização ativa é lido do **mapa de
> identidade** (`inspect(obj).identity`), e não do atributo
> `contexto.organizacao.id`. Acessar o atributo com o objeto expirado (após um
> `commit`/`rollback`) dispara uma recarga que reentra no próprio hook
> `do_orm_execute` — ou seja, uma consulta extra em cada operação.

A organização ativa é escolhida pelo header `X-Organizacao-Id`. Um usuário que
não pertence à organização informada recebe `403`; o administrador da
plataforma pode escolher qualquer organização ativa.

**Camada 2 — banco**: as FKs compostas `(id, organizacao_id)` recusam, por si
sós, o vínculo entre entidades de organizações diferentes.

Agregações em nível *Core* (que selecionam apenas colunas) **também** são
filtradas pelo critério automático: o SQLAlchemy acrescenta o
`WHERE organizacao_id = ?` ao SQL compilado. Ainda assim, os serviços aplicam
também `filtro_organizacao(coluna)` nas agregações do dashboard — a restrição
explícita deixa o código legível e não depende do comportamento do ORM.

### 3.7 RBAC: papéis, permissões e escopo

A matriz papel → permissões vive em **código** (`app/auth/permissions.py`), para
que o modelo de acesso seja versionado, revisável e testável. A tabela `papel`
guarda apenas o **catálogo** (código, nome, nível, escopo) e permite desativar
um papel sem apagar o histórico.

| Papel | Nível | Alcance | Permissões (resumo) |
|---|---|---|---|
| `ADMIN_PLATAFORMA` | 1 | todas as organizações | todas (gestão da plataforma) |
| `ADMIN_ORGANIZACAO` | 2 | todos os recursos da organização | tudo da organização **+** produção |
| `GERENTE` | 2 | todos os recursos da organização | operação da organização + produção |
| `FUNCIONARIO` | 2 | leitura da organização | leitura comercial; produção depende de vínculo de fazenda |
| `GERENTE_FAZENDA` | 3 | fazendas vinculadas | gerência da produção das fazendas vinculadas |
| `OPERADOR` | 3 | fazendas vinculadas | operação de lotes e produção |
| `INSPETOR` | 3 | fazendas vinculadas | registra inspeções e conclui atribuições |

Regras de controle de acesso:

- **Três níveis**: plataforma → organização → fazenda. O vínculo de fazenda
  **nunca** concede permissões de escopo de organização (gerenciar usuários,
  pedidos, pagamentos, documentos…): ele apenas **restringe** o alcance a uma
  fazenda e define o que se pode fazer nela.
- **Anti-escalação**: só quem **já** é `ADMIN_ORGANIZACAO` (ou o
  administrador da plataforma) pode conceder `ADMIN_ORGANIZACAO` — inclusive
  a si mesmo. A verificação olha o papel *atual* do vínculo, não o seu id.
- **Anti-autoelevação de plataforma**: o vínculo `usuario_plataforma` é uma
  tabela **separada** e só é criado pela **CLI** (`python -m app.cli`).
  Nenhum endpoint HTTP permite criá-lo.
- **Último administrador**: a organização não pode ficar sem um
  `ADMIN_ORGANIZACAO` ativo (a desativação é recusada com `409`).
- **Escopo de fazenda**: `ADMIN_ORGANIZACAO` e `GERENTE` têm alcance total de
  fazendas (`fazendas_visiveis = None`); os demais enxergam apenas as fazendas
  vinculadas.

Toda rota de negócio é protegida por `@requer_permissao(...)`, que exige
sessão válida, organização ativa e **todas** as permissões informadas.

### 3.8 CLI de bootstrap

`backend/app/cli.py` (`python -m app.cli`) é a via **segura** para criar os
primeiros acessos:

```bash
cd backend
poetry run python -m app.cli admin-plataforma --email admin@exemplo.com --nome "Admin"
poetry run python -m app.cli admin-organizacao --email dono@exemplo.com --nome "Dono" \
    --organizacao exportacate-demo
poetry run python -m app.cli organizacoes
```

- **Não existe senha padrão**: sem `--senha` ou `--interativo`, a CLI **gera**
  uma senha aleatória e a exibe **uma única vez**; com `--interativo` a senha
  é digitada (com confirmação) sem eco no terminal.
- Todos os usuários criados nascem com **troca de senha obrigatória**
  (`--sem-troca-obrigatoria` desliga).
- O catálogo de papéis é sincronizado antes de qualquer vínculo.
- As operações são idempotentes (rodar de novo não duplica registros).

### 3.9 Invariantes de domínio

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
- **Inspeção vs. atribuição**: `InspecaoQualidade.inspetor_id` registra **quem
  realizou** a inspeção; `InspecaoAtribuicao` registra **a quem** ela foi
  atribuída e **por quem** (`responsavel_id` / `atribuida_por_id`).

O contrato completo está em `docs/API.md` (fonte canônica).

## 4. Frontend

- **Framework**: Next.js 14 (App Router) + React 18 + TypeScript estrito.
- **Estilização**: Tailwind CSS, paleta `primary` (verde).
- **Comunicação**: `frontend/lib/api.ts` é o **único** ponto de acesso HTTP
  (`apiGet`/`apiListar`/`apiPost`/`apiPut`/`apiDelete`), com timeout,
  `AbortController` e erro normalizado (`ApiError` com `code`, `message`,
  `details`). Nenhum componente chama `fetch` diretamente. As chamadas usam
  **URL relativa** (`/api/...`) e `credentials: 'include'`.
- **BFF**: `frontend/app/api/[...path]/route.ts` encaminha a requisição ao
  backend, injeta `Authorization: Bearer` (lendo o cookie `HttpOnly`) e
  `X-Organizacao-Id`, e gerencia o cookie de sessão (gravação no login,
  apagamento no logout). Requisições mutantes exigem o header
  `X-Requested-With` (defesa anti-CSRF).
- **Sessão no cliente**: `frontend/contexts/AuthContext.tsx` +
  `frontend/hooks/useAuth.ts` expõem `{ usuario, organizacaoAtiva,
  organizacoes, permissoes, fazendas, ehAdminPlataforma, entrar, sair,
  trocarOrganizacao, pode }`, alimentados por `GET /api/auth/me`.
- **Proteção de rotas**: `frontend/middleware.ts` redireciona para `/login`
  quando não há cookie de sessão; o layout do grupo `(app)` revalida a sessão
  no servidor antes de renderizar.
- **Permissões na interface**: `frontend/lib/permissions.ts` mapeia rota →
  permissão; o `AppShell` **esconde** os itens de menu sem permissão e mostra o
  seletor de organização (quando o usuário pertence a mais de uma).
- **Tipagem**: `frontend/lib/types.ts` espelha o contrato de `docs/API.md`.
- **Páginas**: Login, Primeiro acesso (troca de senha), Recuperação de senha,
  Dashboard, Fazendas, Pomares, Lotes, Inspeções, Atribuições, Embalagens,
  Embarques, Clientes, Pedidos, Documentos, Pagamentos, Funcionários e
  Administração de Usuários.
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
  `FRONTEND_URL`, `FLASK_ENV`); frontend (`BACKEND_URL` — server-only, usado
  pelo BFF — e `NEXT_PUBLIC_API_URL`, mantida por compatibilidade).

## 6. Dados de exemplo

O seed (`backend/app/seed.py`) popula um cenário coerente e **fictício** de
exportação: 1 organização (tenant), o catálogo de papéis, 5 usuários de acesso
com vínculos de organização e fazenda, 2 fazendas, 3 pomares (Hass, Fortuna,
Breda), 4 funcionários, 5 lotes, 6 inspeções (aprovadas e reprovadas), 4
clientes, 3 pedidos, 2 embarques, 4 embalagens, 6 documentos, 3 pagamentos e
as tabelas associativas.

Características: idempotente, transacional (rollback em erro), não destrutivo,
executado **manualmente** (nunca no start do servidor) e bloqueado por padrão
em bancos externos (`--allow-external`).

**Nenhum usuário nasce com senha padrão**: as senhas são geradas
aleatoriamente e exibidas **uma única vez**, ao final da execução.

```bash
cd backend
poetry run flask db upgrade        # migrations (obrigatório antes do seed)
poetry run python -m app.seed      # popula o cenário de demonstração
```
