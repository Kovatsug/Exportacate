# Auditoria — Concorrência, Sessões e Isolamento Multiusuário

**Branch:** `feat/auth-rbac-multitenancy` (base `4189b43`)
**Data:** 2026-11-30
**Escopo:** concorrência e transações, sessões e contexto de acesso, isolamento
multiusuário/multi-tenant, auditoria de cache em todas as camadas, e validação
do schema PostgreSQL.
**Restrições respeitadas:** nada commitado, pushado, mergeado, implantado; nenhum
banco remoto ou de produção tocado; nenhuma alteração do usuário descartada.

---

## A. Diagnóstico

### A.1 Método

1. **Auditoria somente-leitura** por três subagentes paralelos: (a) backend e
   concorrência, (b) frontend/BFF, (c) banco de dados e migrations.
2. **Verificação empírica** de cada achado com probes descartáveis
   (`%TEMP%\opencode\exp\`), inclusive probes de comportamento do PostgreSQL
   (materialização de `PRIMARY KEY` × `UNIQUE`, `FOR UPDATE` com *outer join*).
3. **Correção mínima** de cada lacuna real, sem reimplementar mecanismo
   existente e sem afrouxecer segurança.
4. **Suíte de concorrência** com threads reais e barreiras de sincronização.
5. **E2E Playwright** com dois contextos de browser isolados.
6. **Revalidação completa**: suíte backend, concorrência em PostgreSQL real,
   lint/formatação/tipos, build e E2E.

### A.2 Ambiente de validação

| Item | Versão / configuração |
|---|---|
| Branch / base | `feat/auth-rbac-multitenancy` / `4189b43` |
| Python | 3.11.9 · Poetry 2.5.2 |
| SQLAlchemy / Flask-SQLAlchemy / psycopg | 2.1.9 / 3.1.1 / 3.3.9 |
| Node / npm | v26.13.0 / 11.20.0 |
| Playwright | 1.56.1 (Chromium 141.0.7390.37, build v1194) |
| PostgreSQL | **16.10 portátil e descartável**, `127.0.0.1:55432` (`trust`) |
| Bancos usados | `exportacate_conc` (concorrência), `exportacate_drift`/`exportacate_drift2` (drift), arquivo SQLite temporário |

> O PostgreSQL foi instalado **apenas** para validação, em diretório temporário.
> Nenhum banco remoto (Supabase), de homologação ou de produção foi acessado
> ou alterado. Nenhuma migration foi aplicada fora de bancos descartáveis.

### A.3 Diagnóstico por camada

| Camada | Estado encontrado |
|---|---|
| Sessão ORM | `Session.get()` devolvia objeto de outro tenant pelo *identity map* (sem SQL, sem filtro) |
| Contexto | `before_request` gravava `sessao.organizacao_ativa_id` (GET virava escrita, com `commit()`) |
| Transações | Rota de leitura→escrita sem lock em quantidades, status, número de documento e "último admin" |
| Scope ORM | `SELECT ... FOR UPDATE` sem `of=` → erro 500 em PostgreSQL no *outer join* |
| Schema | Drift models×schema no PostgreSQL (2 `UNIQUE` redundantes) e falha da migration (`DuplicateTable`) |
| BFF | Sem `Cache-Control`/`Vary`, sem limite de corpo, sem timeout, loop de redirecionamento |
| Frontend | Troca de organização sem `router.refresh()`/refetch; `AuthContext` zerava contexto em qualquer erro |

---

## B. Vulnerabilidades e defeitos encontrados

Severidade: **C** = crítico, **A** = alto, **M** = médio, **B** = baixo.
"Status" reflete o estado **nesta branch, após as correções**.

| # | Sev. | Camada | Achado | Impacto | Status |
|---|---|---|---|---|---|
| B1 | **C** | Backend | `Session.get()` devolvia entidade de outra organização via *identity map* (sem emitir SQL, logo sem o filtro automático de tenant) | **Fuga de dados entre tenants** confirmada empiricamente | **Corrigido** (`SessaoComEscopo`) |
| B2 | **C** | Banco | Migration multi-tenant falhava no PostgreSQL (`DuplicateTable: relation "uq_lote_embalagem" already exists`) | Branch **não aplicável** em PostgreSQL | **Corrigido** |
| B3 | **A** | Backend | `before_request` fazia escrita + `commit()` (persistia `organizacao_ativa_id`) | GET virava escrita; lock de linha em `sessao`; *last-writer-wins* com o mesmo token em paralelo; podia **confirmar estado alheio** | **Corrigido** (tenant re-resolvido por requisição; coluna vira *dica*) |
| B4 | **A** | Backend | *Write-skew* de quantidades (embalagem acima da colheita; atendimento acima do pedido) | Quantidade negativa/violada com escritas simultâneas | **Corrigido** (lock de linha + revalidação) |
| B5 | **A** | Banco | Sem `UNIQUE (organizacao_id, tipo, numero)` em `documento_exportacao` | Dois documentos com o mesmo número na mesma organização | **Corrigido** (revision `c4d5e6f7a8b9`) |
| B6 | **A** | Backend | "Último admin" não era atômico | Organização ficava **sem administrador** (lockout) em requisições simultâneas | **Corrigido** (lock + revalidação) |
| B7 | **M** | Backend | Transições de status por leitura→escrita (embarque, atribuição, pagamento) | Dupla transição de estado em concorrência | **Corrigido** (bloqueio + revalidação) |
| B8 | **M** | Backend | `FOR UPDATE` sem `of=` → `FOR UPDATE cannot be applied to the nullable side of an outer join` | **HTTP 500** em `POST /api/embarques/<id>/pedidos` no PostgreSQL | **Corrigido** |
| B9 | **M** | Backend | Contexto herdado vazava entre requisições (limpeza só no `teardown_appcontext`) | Requisição seguinte podia herdar contexto de tenant anterior | **Corrigido** (`ContextoSuspenso` + `teardown_request`) |
| B10 | **M** | Banco | Drift models×schema no PostgreSQL: `UNIQUE` redundante sobre as colunas da PK | `compare_metadata` reportava `add_constraint`; schema≠models | **Corrigido** |
| B11 | **M** | Frontend | Loop `/login ↔ /dashboard` com cookie de organização inválida | Página inalcançável (travamento do app) | **Corrigido** (retry do BFF + layout sem redirect-loop) |
| B12 | **A** | Frontend/BFF | Respostas do BFF sem `Cache-Control: no-store` nem `Vary: Cookie, Authorization` | Cache compartilhado poderia **servir dados de um tenant a outro** | **Corrigido** |
| B13 | **A** | Frontend | Troca de organização sem `router.refresh()` nem refetch das listagens | Tela continuava exibindo **dados do tenant anterior** | **Corrigido** |
| B14 | **M** | Frontend | `AuthContext` zerava o contexto em **qualquer** erro (inclusive 403) | Troca de tenant ou permissão negada derrubavam a sessão do usuário | **Corrigido** (somente 401 encerra a sessão) |
| B15 | **M** | BFF | Corpo da requisição sem limite | Envio ilimitado ao backend (superfície de DoS) | **Corrigido** (1 MiB → `413`) |
| B16 | **M** | BFF | `fetch` sem timeout | Requisição pendurada indefinidamente | **Corrigido** (15 s → `504`/`502`) |
| B17 | **B** | Frontend | Sem headers de segurança (CSP, HSTS, `X-Content-Type-Options`, …) | Superfície de XSS/clickjacking | **Corrigido** (`next.config.js`) |
| B18 | **M** | Banco | `usuario.email` case-sensitive (unicidade e login) | `Ana@x.com` e `ana@x.com` são usuários distintos | **PENDENTE** (exige auditoria de dados antes de índice funcional) |
| B19 | **B** | Frontend | Cookie `exportacate_org` compartilhado entre abas do mesmo navegador | Uma aba pode sobrescrever o tenant de outra | **PENDENTE** (documentado; comportamento por design do cookie de organização) |

---

## C. Auditoria de cache (todas as camadas)

| Camada | Situação encontrada | Correção | Estado |
|---|---|---|---|
| **Next.js — Server Components** | `app/page.tsx` e `app/(app)/layout.tsx` podiam ser cacheados com dados de sessão | `export const dynamic = 'force-dynamic'` | ✅ |
| **Next.js — Route Handler (BFF)** | Resposta do proxy **sem** `Cache-Control` e sem `Vary` → cache intermediário/CDN podia reusar a resposta de um tenant para outro | `Cache-Control: no-store, no-cache, must-revalidate, private` + `Vary: Cookie, Authorization` + `dynamic = 'force-dynamic'` | ✅ |
| **`fetch` (servidor → API)** | Podia reaproveitar resposta em cache do Next | `cache: 'no-store'` em `lib/api.ts`, no layout e no BFF | ✅ |
| **`fetch` (browser → BFF)** | Mesma política | `cache: 'no-store'` em `lib/api.ts` | ✅ |
| **Backend — resposta HTTP** | Sem cache de aplicação; sessão do ORM por *app context* | Mantido; `db.session.remove()` no teardown | ✅ |
| **Backend — permissões** | Permissões podem ser reavaliadas com o tenant errado se o contexto for reusado | Permissões recalculadas **a cada requisição** a partir do tenant ativo (`resolver_contexto`) | ✅ |
| **Backend — SQLAlchemy (identity map)** | `Session.get()` devolvia objeto de outro tenant **sem emitir SQL** (fora do alcance de qualquer filtro) | `SessaoComEscopo.get()` compara `organizacao_id` e devolve `None` | ✅ |
| **Backend — SQLAlchemy (compiled cache)** | Critério de tenant capturado por *closure* (não por argumento padrão), evitando reuso de SQL compilado de outro tenant | Mantido (`app/auth/escopo.py`) | ✅ |

**Conclusão do bloco:** nenhuma camada mantinha dados de sessão/tenant em cache
compartilhado após as correções. O único cache por tenant é o *identity map* do
SQLAlchemy, e ele passou a ser verificado na fronteira (`Session.get`).

---

## D. Concorrência, transações e bloqueios

### D.1 Defeitos de concorrência corrigidos

| Regra de negócio | Mecanismo | Garantia |
|---|---|---|
| Quantidade embalada ≤ quantidade colhida | `SELECT ... FOR UPDATE` (`of=model`) na linha do lote + revalidação dentro da transação | Sem *write-skew* |
| Quantidade atendida ≤ quantidade solicitada | idem, na linha do pedido | idem |
| Número de documento único por (organização, tipo) | `UNIQUE (organizacao_id, tipo, numero)` no banco | Atomicidade do banco |
| Organização sempre com ≥ 1 admin ativo | Lock da organização + recontagem | Sem janela de lockout |
| Transições de status (embarque, atribuição, pagamento) | Lock da linha + revalidação do estado atual | Uma única transição vencedora |

### D.2 Integridade transacional do contexto

- `before_request` **não grava nada** e **não faz `commit()`**.
- O tenant é re-resolvido em **todas** as requisições, a partir do cabeçalho
  `X-Organizacao-Id` e dos vínculos ativos do usuário.
- `sessao.organizacao_ativa_id` permanece apenas como **dica** (nunca
  autoridade), eliminando o *last-writer-wins* quando o mesmo token é usado em
  paralelo com cabeçalhos diferentes.
- `teardown_request` (não apenas `teardown_appcontext`) encerra a requisição e
  restaura o contexto anterior — o `teardown_appcontext` sozinho vazava para a
  requisição seguinte.

### D.3 Comportamento do PostgreSQL discovered por execução real

| Fato | Consequência | Correção |
|---|---|---|
| `PRIMARY KEY (a,b)` + `UNIQUE (a,b)` no mesmo `CREATE TABLE` → **um único** índice | Drift models×schema + conflito de nome de índice | `UNIQUE` redundante removida (PK composta já garante unicidade) |
| Nome de constraint `UNIQUE` = nome de índice, único por *schema* | `DuplicateTable` ao recriar a tabela | Liberar o nome antes do `CREATE TABLE` |
| `RENAME TABLE` não renomeia constraints | PK ficava `*_novo_pkey` | Renomeação explícita da PK |
| `FOR UPDATE` com *outer join* e lado nulo | Erro 500 | `of=<model>` restringe o lock |

---

## E. Sessões, contexto e isolamento multiusuário

| Aspecto | Comportamento final |
|---|---|
| Sessões independentes | Logout/revogação de um usuário **não** derruba a sessão de outro; a revogação é escopada por organização |
| Contexto herdado | Suspenso no início da requisição e **restaurado** ao fim (tokens `ContextoSuspenso`) |
| Contexto entre threads | `ContextVar` + app context próprio por thread — verificado em teste |
| Troca de organização | Mesmo token + cabeçalho diferente → tenant diferente, com revalidação de permissões; o frontend refaz a carga (`router.refresh()` + refetch por tenant) |
| Cookie de organização obsoleto | Backend responde `ORGANIZACAO_NAO_ACESSIVEL` (403 com código próprio); o BFF **limpa o cookie** e repete a requisição sem o cabeçalho — sem loop de redirecionamento |
| Sessão encerrada | Somente **401** zera o contexto no `AuthContext`; 403 (permissão/tenant) mantém a sessão |
| Segredos | Senha com `scrypt`; token opaco com hash SHA-256; `HttpOnly` + `SameSite=Lax` + `Secure` (produção); anti-CSRF no BFF |

---

## F. Testes automatizados

### F.1 Backend — `backend/tests/test_concorrencia.py` (18 testes)

Suíte de concorrência e isolamento multiusuário. As ações rodam em **threads
reais**, sincronizadas por `threading.Barrier` (a barreira é atravessada por
todas as threads **antes** da operação, e o teste falha se ela não for
realmente atravessada). Cada thread entra em um **app context próprio** — sem
isso as threads compartilhariam a mesma sessão e a mesma transação.

| Cenário | Testes | O que prova |
|---|---|---|
| **A** — mesma organização | 1 | Dois usuários da mesma organização, com escopos diferentes, não se enxergam |
| **B** — organizações diferentes | 2 | Duas organizações em requisições simultâneas não se enxergam; token de uma organização não acessa a outra |
| **C** — fazendas diferentes | 1 | Usuário vinculado a uma fazenda não enxerga as demais da mesma organização |
| **D** — alternância de contexto | 3 | O contexto não vaza entre requisições, não vaza entre threads e o contexto anterior é restaurado ao fim |
| **E** — sessões independentes | 2 | Logout de um usuário não derruba a sessão de outro; sessões simultâneas não se confundem |
| **F** — troca de organização | 1 | O mesmo token, com cabeçalhos de organização diferentes, resolve o tenant pedido |
| **G** — concorrência de operações | 6 | Quantidade embalada, quantidade atendida, número de documento, "último admin", transição de status e conclusão de atribuição — todos com escrita **simultânea** |
| **Extra** — sessão do ORM | 2 | `Session.get()` não devolve objeto de outra organização; a sessão não persiste tenant fora do contexto |

**Determinismo:** nos cenários "ler → escrever", a linha é bloqueada na
transação principal (`_segurar_linha`) e só é liberada quando as duas sessões
concorrentes estão **de fato** esperando o lock (verificado em
`pg_stat_activity`) — sem `sleep` e sem sincronização por tempo.

**Banco:** `TEST_CONCURRENCY_DATABASE_URL` (PostgreSQL) ou arquivo SQLite
(`journal_mode=WAL` + `busy_timeout`). Os 6 testes que dependem de
`SELECT ... FOR UPDATE` são **ignorados** no SQLite (onde a cláusula é ignorada
pelo próprio banco).

### F.2 Frontend — E2E Playwright (`frontend/e2e/isolamento.spec.ts`, 4 testes)

Dois **contextos de browser isolados** (`browser.newContext()`), simulando dois
usuários simultâneos na mesma máquina:

1. Isolamento entre organizações — os dados de uma organização **não** aparecem
   para a outra.
2. Sessões independentes — encerrar a sessão de um usuário **não** derruba a do
   outro.
3. Troca de organização — o seletor troca o tenant e a listagem passa a exibir
   os dados da nova organização.
4. Cookie de organização inválido — o app **não trava** e não entra em loop de
   redirecionamento.

Dados determinísticos: `backend/scripts/e2e.py` (fixture + servidor da API com
`--serve`).

### F.3 Resultado da validação

| Verificação | Comando | Resultado |
|---|---|---|
| Suíte backend (SQLite) | `poetry run pytest -q --no-cov` | **451 passed, 6 skipped** (172,70 s) |
| Concorrência (PostgreSQL 16) | `TEST_CONCURRENCY_DATABASE_URL=… poetry run pytest tests/test_concorrencia.py -q --no-cov` | **18 passed** (13,13 s) |
| Concorrência (SQLite) | `poetry run pytest tests/test_concorrencia.py -q --no-cov` | 12 passed, 6 skipped |
| Lint backend | `poetry run ruff check .` | All checks passed |
| Formatação backend | `poetry run ruff format --check .` / `black --check .` | 106 / 110 arquivos sem alterações |
| Tipos backend | `poetry run mypy app` | no issues found in 80 source files |
| Tipos frontend | `npm run typecheck` | sem erros |
| Lint frontend | `npm run lint` | No ESLint warnings or errors |
| Build frontend | `npm run build` | OK |
| E2E | `npm run test:e2e` | **4 passed** (30,3 s) |
| Drift models×schema (PostgreSQL) | `compare_metadata` | **0 divergências** |
| Drift models×schema (SQLite) | `compare_metadata` | **0 divergências** |
| Ciclo de migration (PostgreSQL) | `upgrade` → `downgrade` → `upgrade` | **OK**, 0 divergências |

---

## G. Alterações realizadas

### G.1 Backend

| Arquivo | Alteração |
|---|---|
| `backend/app/sessao_orm.py` | **novo** — `SessaoComEscopo`: `Session.get()` nunca devolve objeto de outro tenant |
| `backend/app/__init__.py` | `db` com `session_options={"class_": SessaoComEscopo}`; `create_app(..., database_uri=…)`; `teardown_request` + `teardown_appcontext`; handlers de erro |
| `backend/app/auth/http.py` | `resolver_contexto` **sem escrita** e com código `ORGANIZACAO_NAO_ACESSIVEL`; `carregar_contexto` devolve `ContextoSuspenso` |
| `backend/app/auth/contexto.py` | `ContextoSuspenso`, `suspender_contexto`, `definir_contexto`, `limpar_contexto` |
| `backend/app/auth/sessoes.py` | Revogação escopada por organização; sessão independente por usuário |
| `backend/app/auth/escopo.py` | `buscar_escopado_para_atualizar` com `with_for_update(of=model)`; `_bloquear_organizacao` |
| `backend/app/services/embalagem_service.py` | Quantidade embalada revalidada sob lock |
| `backend/app/services/embarque_service.py` | Transição de status e vínculo de pedidos sob lock (corrige o 500 do *outer join*) |
| `backend/app/services/inspecao_service.py`, `inspecao_atribuicao_service.py` | Conclusão concorrente de atribuição serializada |
| `backend/app/services/usuario_service.py` | "Último admin" atômico (lock + recontagem) |
| `backend/app/services/dashboard_service.py` | Agregações por tenant (sem produto cartesiano entre organizações) |
| `backend/app/models/documento_exportacao.py` | `UNIQUE (organizacao_id, tipo, numero)` |
| `backend/app/models/associations.py` | `UNIQUE` redundante removida de `lote_embalagem` e `embarque_pedido` (a PK composta já garante a unicidade) |
| `backend/app/config.py` | URI de banco parametrizável por `create_app` (permite banco exclusivo de teste) |
| `backend/migrations/versions/b7d3f9c21a04_…` | Correções de execução no PostgreSQL (liberação do nome do índice e renomeação da PK) |
| `backend/migrations/versions/f3c8a1d27b40_…` | `UNIQUE` redundante removida da spec final; specs *legadas* (do `downgrade`) preservadas |
| `backend/migrations/versions/c4d5e6f7a8b9_…` | **novo** — `UNIQUE (organizacao_id, tipo, numero)` |
| `backend/tests/test_concorrencia.py` | **novo** — 18 testes (cenários A–G + sessão do ORM) |
| `backend/scripts/e2e.py` | **novo** — fixture determinístico + servidor da API para o E2E |

### G.2 Frontend

| Arquivo | Alteração |
|---|---|
| `frontend/app/api/[...path]/route.ts` | `Cache-Control: no-store…` + `Vary: Cookie, Authorization`; `dynamic = 'force-dynamic'`; limite de corpo (1 MiB → `413`); timeout (15 s → `504`/`502`); retry sem o cabeçalho de organização e limpeza do cookie em `ORGANIZACAO_NAO_ACESSIVEL` |
| `frontend/contexts/AuthContext.tsx` | Somente **401** encerra a sessão; `trocarOrganizacao` com `router.refresh()` |
| `frontend/hooks/useListagem.ts` | Refetch por tenant (a listagem passa a refletir a organização ativa) |
| `frontend/app/(app)/layout.tsx` | `dynamic = 'force-dynamic'`; sem redirect-loop em 403 |
| `frontend/app/(app)/dashboard/page.tsx` | Dashboard refaz a carga por tenant |
| `frontend/lib/api.ts` | `cache: 'no-store'` |
| `frontend/next.config.js` | Headers de segurança |
| `frontend/e2e/isolamento.spec.ts`, `frontend/playwright.config.ts` | **novos** — E2E multi-tenant com 2 contextos de browser isolados |
| `frontend/package.json` / `package-lock.json` | `@playwright/test@1.56.1` |

### G.3 Documentação

- `docs/AUDITORIA_CONCORRENCIA_SESSOES.md` — este documento.
- `docs/DB_REVIEW.md` — seção 3.9 (`PRIMARY KEY` × `UNIQUE` redundante) e seção 5
  (PostgreSQL: bloqueio B1 resolvido).
- `backend/README.md` — revisões do banco, validação em PostgreSQL/SQLite,
  suíte de concorrência e `TEST_CONCURRENCY_DATABASE_URL`.
- `docs/RELATORIO_FINAL.md` — números de teste e status da validação
  atualizados.

---

## H. Pendências e riscos residuais

| # | Pendência | Severidade | Motivo da não execução | Ação recomendada |
|---|---|---|---|---|
| H1 | `usuario.email` case-sensitive | Média | Um índice funcional (`UNIQUE (lower(email))`) exige **auditoria prévia dos dados** (e-mails duplicados com caixa diferente); aplicá-lo sem auditoria pode fazer a migration falhar em produção | Auditar `SELECT lower(email), count(*) FROM usuario GROUP BY 1 HAVING count(*) > 1` e, se limpo, criar nova revision |
| H2 | Cookie `exportacate_org` compartilhado entre abas | Baixa | Alterar a semântica do cookie é decisão de produto (o cookie organiza a sessão, não a aba) | Documentar o comportamento ou mover a organização para o corpo da sessão |
| H3 | Aplicação das migrations no PostgreSQL remoto | Bloqueador | Requer ação humana; o banco remoto está em `6625e26bd78c` | `flask db upgrade` em *staging* com backup antes de produção |
| H4 | `DATABASE_URL` do Supabase sem `?pgbouncer=true` | Média | Configuração do ambiente remoto | Ajustar a URL (pooler transacional + psycopg3) |
| H5 | RLS do PostgreSQL | Baixa (decisão) | O *role* `postgres` tem `BYPASSRLS`; ativar agora daria falsa sensação de isolamento | Criar um *role* de aplicação sem `BYPASSRLS` e ativar as políticas |
| H6 | Commitar a branch | — | Nenhum commit foi executado (restrição da tarefa) | Revisar o diff e abrir o PR |

**Nenhuma pendência bloqueia o veredito**: H1 e H2 são melhorias de robustez
sem impacto no isolamento já garantido; H3–H6 dependem de ação humana.

---

## I. Veredito

### I.1 Critérios de aceitação

| Critério | Resultado |
|---|---|
| Correções de concorrência, sessões e isolamento | ✅ Implementadas e validadas |
| Auditoria de cache em todas as camadas | ✅ Implementada e validada |
| Testes de concorrência **simultâneos** (com barreiras) | ✅ 18 testes, threads reais, PostgreSQL real |
| Cenários A–G | ✅ Todos implementados e passando |
| E2E com dois contextos de browser isolados | ✅ 4 testes passando |
| Schema PostgreSQL executado (não apenas inspecionado) | ✅ `upgrade`/`downgrade`/`upgrade` + drift 0 |
| Ruff / Black / Mypy / TypeScript / ESLint / build | ✅ Todos aprovados |
| Sem commit, push, PR, merge ou deploy | ✅ Respeitado |
| Sem tocar banco de produção ou Supabase | ✅ Respeitado |

### I.2 Classificação

> ## ✅ **IMPLEMENTADO E VALIDADO**
>
> As lacunas de concorrência, sessões, isolamento multiusuário e cache foram
> **corrigidas** e **validadas empiricamente** — a suíte backend (451 passed,
> 6 skipped), a suíte de concorrência em PostgreSQL 16 (18 passed), o E2E
> Playwright (4 passed), o drift models×schema (0 em PostgreSQL e SQLite) e
> todas as verificações de lint, formatação, tipagem e build.
>
> Restam **2 pendências de robustez** (H1 `email` case-sensitive, H2 cookie
> compartilhado entre abas) e **ações humanas** (aplicação da migration no
> PostgreSQL remoto, ajuste do pooler, commit/PR) — nenhuma delas decorre de
> falha de isolamento entre organizações.
