# Relatório Final — Exportacate Multi-tenant + RBAC

**Branch:** `feat/auth-rbac-multitenancy` (a partir de `develop`)
**Data:** 2026-11-30
**Escopo:** evolução do Exportacate (Flask + Next.js + PostgreSQL) para multi-tenant com autenticação, RBAC em 3 níveis, isolamento real entre organizações, controle de acesso por fazenda e gestão de usuários/vínculos.

> Nada foi commitado, mergeado, pushado ou implantado. Nenhuma migration foi executada no banco remoto.

---

## 1. Arquitetura

### 1.1 Sessão e contrato da API

**Decisão:** BFF (Route Handler nativo do Next.js) + cookie `HttpOnly` first-party `SameSite=Lax` + **token opaco revogável** no banco (hash SHA-256).

O backend **mantém o contrato REST puro** (`Authorization: Bearer`), sem dependência de Supabase/JWT — continua utilizável por `curl`, Swagger e integrações. O navegador nunca conversa com o Flask: o token vive no cookie `HttpOnly` gerenciado pelo BFF, que o encaminha como `Authorization: Bearer`.

| Peça | Arquivo | Responsabilidade |
|---|---|---|
| Hash de senha | `backend/app/auth/senhas.py` | `scrypt` (werkzeug) para senhas; SHA-256 para tokens opacos |
| Sessões | `backend/app/auth/sessoes.py` | emissão, validação, renovação e revogação (global ou escopada por tenant) |
| Contexto | `backend/app/auth/contexto.py` | `ContextoAcesso` em `ContextVar` (quem está, em qual tenant, com quais permissões) |
| Escopo | `backend/app/auth/escopo.py` | filtro automático de tenant (`with_loader_criteria`) + escopo de fazenda |
| Permissões | `backend/app/auth/permissions.py` | matriz papel → permissões (fonte de verdade do RBAC) |
| HTTP | `backend/app/auth/http.py` | extração do token, resolução da organização ativa (`X-Organizacao-Id`) |
| Decorators | `backend/app/auth/decorators.py` | `@autenticado` e `@requer_permissao(...)` |

Fluxo: `Browser → POST /api/auth/login (via BFF) → Flask → { token } → BFF grava cookie HttpOnly → Browser → GET /api/fazendas → BFF → Authorization: Bearer → Flask`.

### 1.2 Tenant

**Decisão:** `organizacao_id` desnormalizado nas **13 tabelas de negócio** + **FKs compostas** `(id, organizacao_id)`.

Filtrar por tenant sem junção; o próprio banco recusa vínculos entre organizações diferentes. A FK composta em `usuario_fazenda` garante o mesmo para os vínculos de fazenda.

### 1.3 RBAC em 3 níveis

**Decisão:** matriz papel → permissões **em código** (`app/auth/permissions.py`); a tabela `papel` é apenas catálogo.

| Nível | Papéis | Onde vive |
|---|---|---|
| Plataforma | `ADMIN_PLATAFORMA` | tabela **separada** `usuario_plataforma` (impede autoelevação) |
| Organização | `ADMIN_ORGANIZACAO`, `GERENTE`, `FUNCIONARIO` | `usuario_organizacao.papel_id` |
| Fazenda | `GERENTE_FAZENDA`, `OPERADOR`, `INSPETOR` | `usuario_fazenda.papel_id` |

Regras estruturantes:

- **Não ampliação:** um vínculo de fazenda concede **apenas** `PERMISSOES_FAZENDA`; nunca amplia poderes de organização. `PERMISSOES_ORGANIZACAO` e `PERMISSOES_FAZENDA` são conjuntos disjuntos.
- **Anti-escalação:** só quem já é `ADMIN_ORGANIZACAO` (ou o admin da plataforma) concede `ADMIN_ORGANIZACAO` — inclusive a si mesmo.
- **Credencial global:** a senha vive na tabela `usuario` (global). Por isso só o `ADMIN_ORGANIZACAO` redefine senha de terceiros, e a redefinição é recusada quando o usuário participa de outra organização.
- **Desativação por organização:** desativar um usuário desliga apenas o vínculo (e as sessões) da organização ativa.

### 1.4 Escopo: aplicação + banco

**Camada 1 — aplicação** (`app/auth/escopo.py`): filtro explícito nos serviços (`BaseService.base_query()` / `escopo()` / `get_or_404()` — um serviço novo nasce isolado) **+** filtro automático (`do_orm_execute` + `with_loader_criteria`) como defesa em profundidade.

Três armadilhas documentadas e tratadas:

1. O tenant é capturado por **fechamento** (closure), não como argumento padrão de lambda — com argumento padrão o SQLAlchemy reutiliza o SQL compilado de outro tenant (vazamento cross-tenant).
2. O critério captura a **classe** do modelo, não o *proxy* que o ORM entrega (`model is Fazenda` falhava → HTTP 500).
3. O id da organização ativa é lido do **mapa de identidade** (`inspect(obj).identity`), não do atributo `contexto.organizacao.id` — o atributo, com o objeto expirado, dispara uma recarga que reentra no próprio hook (um SELECT extra por operação).

**Camada 2 — banco:** FKs compostas `(id, organizacao_id)` recusam, por si sós, o vínculo entre entidades de organizações diferentes.

Agregações em nível *Core* (que selecionam apenas colunas) **também** são filtradas pelo critério automático (verificado no SQL gerado: `WHERE inspecao_atribuicao.organizacao_id = ?`). Ainda assim os serviços aplicam `filtro_organizacao()` explicitamente — legibilidade e independência do comportamento do ORM. `filtro_organizacao()` agora **falha fechado** (levanta `AuthorizationError` sem contexto) em vez de devolver uma cláusula tautológica.

### 1.5 CLI de bootstrap

`backend/app/cli.py` + `backend/app/services/bootstrap_service.py`: `admin-plataforma`, `admin-organizacao`, `usuario-organizacao`, `organizacao`, `organizacoes`. **Sem senha padrão no repositório**: a CLI gera senha aleatória e a exibe **uma única vez**; todo usuário nasce com troca de senha obrigatória; operações idempotentes.

### 1.6 Decisões de produto

- **RLS não ativado agora:** o role `postgres` do Supabase tem `BYPASSRLS`, ou seja, as políticas não se aplicariam — ativar daria falsa sensação de isolamento. Fica como camada futura, junto com um role de aplicação sem `BYPASSRLS`.
- **Inspeções:** entidade nova `InspecaoAtribuicao` (responsável / atribuída_por) mantendo `InspecaoQualidade.inspetor_id` como "quem realizou" — os dois eixos (tarefa pendente × resultado) ficam separados.

---

## 2. Banco

### 2.1 Migration

`backend/migrations/versions/f3c8a1d27b40_multi_tenancy_rbac.py` (79 KB), `down_revision = "b7d3f9c21a04"`.

- **8 tabelas novas:** `organizacao`, `papel`, `usuario`, `usuario_organizacao`, `usuario_plataforma`, `sessao`, `usuario_fazenda`, `inspecao_atribuicao`.
- **13 tabelas recriadas** com `organizacao_id NOT NULL`, `UNIQUE (id, organizacao_id)` e FKs compostas `(pai_id, organizacao_id) → pai(id, organizacao_id)` com `ON DELETE RESTRICT`.
- **Backfill:** organização legada determinística (`00000000-0000-4000-8000-000000000001`) + catálogo de 7 papéis, ambos idempotentes (`ON CONFLICT DO NOTHING`).
- Estratégia: recriar tabela (`CREATE <t>_novo` → `INSERT…SELECT` → `DROP` → `RENAME`), `PRAGMA foreign_keys=OFF/ON` no SQLite, remoção das FKs legadas no PostgreSQL antes do `DROP`.

### 2.2 Validação executada (SQLite **e** PostgreSQL 16 descartável)

| Verificação | Resultado |
|---|---|
| `upgrade` do zero | OK — `6625e26bd78c` → `b7d3f9c21a04` → `f3c8a1d27b40` → `c4d5e6f7a8b9` |
| `compare_metadata` (schema migrado × models) | **0 divergências** — SQLite **e** PostgreSQL 16 |
| `downgrade b7d3f9c21a04` → `upgrade` | **0 divergências** |
| `downgrade base` → `upgrade` | **0 divergências** |
| `PRAGMA foreign_key_check` | sem violações em todas as etapas |
| Seed sobre o schema migrado | 69 criados + 7 existentes; login com senha errada → 401; rota de negócio sem token → 401 |
| `flask db check` (subagente DB) | "No new upgrade operations detected." |
| Insert com `fazenda_id` de outra org | **recusado** pelo banco (`FOREIGN KEY constraint failed`) |
| Suíte de concorrência (18 testes, threads reais) | **18 passed** no PostgreSQL 16 |

> A auditoria de concorrência e isolamento multiusuário instalou um **PostgreSQL
> 16.10 portátil e descartável** (diretório temporário, `127.0.0.1:55432`)
> apenas para validação. O caminho de DDL do PostgreSQL foi **executado**, não
> apenas conferido por inspeção. Nenhum banco remoto (Supabase) ou de produção
> foi tocado. Detalhes em
> [`AUDITORIA_CONCORRENCIA_SESSOES.md`](AUDITORIA_CONCORRENCIA_SESSOES.md).

### 2.3 Correção de índice

Os índices `ix_pomar_variedad` / `ix_lote_colheita_variedad` (criados pela migration `b7d3f9c21a04`, já aplicada em produção) foram renomeados para `..._variedade` nos models e no `upgrade` da migration nova — o `downgrade` restaura o nome antigo, reconstruindo exatamente o estado anterior.

### 2.4 Pendências externas (não executáveis aqui)

- O PostgreSQL remoto do Supabase está na revision `6625e26bd78c` e precisa de `b7d3f9c21a04` + `f3c8a1d27b40` + `c4d5e6f7a8b9` aplicadas por um humano.
- `DATABASE_URL` usa pooler transacional **sem** `?pgbouncer=true` — risco de erro do psycopg3 com prepared statements.
- A aplicação da migration no PostgreSQL remoto ainda exige *staging* com backup: a validação local prova que o DDL funciona, mas não substitui o teste com dados reais.

---

## 3. Backend

**106 rotas** `/api` (105 antes + `/api/atribuicoes/responsaveis`). 16 blueprints; **todas** as rotas de negócio têm `@requer_permissao`.

### 3.1 Núcleo de segurança (`backend/app/auth/`)

`permissions.py` (matriz), `senhas.py` (scrypt + SHA-256), `sessoes.py` (emissão/revogação), `contexto.py` (`ContextoAcesso`, `id_organizacao`), `escopo.py` (escopo de tenant e de fazenda), `http.py` (token, organização ativa), `decorators.py` (`@autenticado`, `@requer_permissao`).

### 3.2 Serviços

12 refatorados com escopo; novos: `auth_service.py`, `usuario_service.py`, `inspecao_atribuicao_service.py`, `bootstrap_service.py`.

### 3.3 Rotas novas

`/api/auth/*` (login, logout, `/me`, troca de senha, recuperação, redefinição), `/api/usuarios/*` (CRUD, catálogo de papéis, vínculos de fazenda, redefinição de senha), `/api/organizacoes` (plataforma), `/api/atribuicoes/*` (ciclo de vida + `/responsaveis`).

### 3.4 Regra de escopo por fazenda (refinamento relevante)

O vínculo de nível fazenda concede **apenas** permissões de escopo FAZENDA (`PERMISSOES_FAZENDA`) — nunca permissões de escopo ORGANIZAÇÃO. Consequência: um `INSPETOR` de fazenda registra inspeções e conclui atribuições, mas **não** gerencia usuários, pedidos ou pagamentos da empresa. O vínculo de organização pode ser mais amplo (relação "superior ⊇ inferior"), mas o vínculo de fazenda **nunca amplia** o que o vínculo de organização não deu.

### 3.5 Bugs corrigidos durante a implementação

| # | Bug | Impacto | Correção |
|---|---|---|---|
| 1 | Lambda com argumento padrão no `with_loader_criteria` | SQL compilado de outro tenant reutilizado → **vazamento entre organizações** | Tenant capturado por fechamento |
| 2 | ORM entrega *proxy* (`_WrapUserEntity`) ao critério | `model is Fazenda` falhava → **HTTP 500** | Factories capturam a classe |
| 3 | `ContextoAcesso` não limpo entre requisições | Requisição anônima herdava contexto anterior | `before_request` limpa antes de carregar |
| 4 | `BaseService.contexto()` colidia com o contexto de acesso | Quebrava serviços derivados | Renomeado para `contexto_acesso()` |
| 5 | `NameError` em `UsuarioService.desativar` | 500 ao desativar usuário | Corrigido |
| 6 | `PUT /api/usuarios/<id>` permitia autoelevação | Escalada de privilégio | Verificação olha o papel **atual** do vínculo |
| 7 | `POST /api/usuarios` permitia `GERENTE` criar `ADMIN_ORGANIZACAO` | Escalada de privilégio | Exigido `ADMIN_ORGANIZACAO` (ou plataforma) |
| 8 | Admin da plataforma sem seleção de tenant | Sem acesso a nenhuma organização | `resolver_contexto` aceita qualquer organização ativa |
| 9 | `fazendas: []` vs `None` em `/auth/me` | Ambiguidade entre "sem fazendas" e "todas" | `None` = todas; `[]` = nenhuma |
| 10 | `prazo` da atribuição chegava como texto JSON | **400** em toda criação com prazo | Parser de data ISO |
| 11 | Leitura de `contexto.organizacao.id` com objeto expirado | **SELECT extra** por operação + reentrada no hook | Id lido do mapa de identidade |
| 12 | Vínculo de fazenda concedia permissões de organização | Escopo de fazenda virava inútil | Vínculo concede só `PERMISSOES_FAZENDA` |

---

## 4. Frontend

**21 rotas** de build. BFF em `frontend/app/api/[...path]/route.ts` com cookie `HttpOnly`, anti-CSRF (`X-Requested-With: XMLHttpRequest` obrigatório em POST/PUT/PATCH/DELETE → 403 sem ele) e repasse de `X-Organizacao-Id`.

| Peça | Arquivo | Responsabilidade |
|---|---|---|
| Sessão e permissões | `frontend/contexts/AuthContext.tsx` | consome `GET /api/auth/me`, expõe `pode(permissao)`, organização ativa, troca de tenant |
| Guarda de rota | `frontend/components/auth/PermissionGuard.tsx` | bloqueia telas sem permissão (a autorização real é do backend) |
| Mapa rota → permissão | `frontend/lib/permissions.ts` | espelha `backend/app/auth/permissions.py` |
| Sessão (presence) | `frontend/middleware.ts` | redireciona para `/login` sem cookie; `/login` → `/dashboard` com cookie |
| Layout protegido | `frontend/app/(app)/layout.tsx` | valida a sessão **no servidor** e redireciona para `/primeiro-acesso` quando a troca de senha é obrigatória |

Telas: login, primeiro acesso, recuperação de senha, dashboard, 12 listagens de domínio, **atribuições** (criar/concluir/cancelar respeitando `inspecoes:atribuir` e `atribuicoes:concluir`) e **administração de usuários** (CRUD, papéis, vínculos de fazenda).

Menu do `AppShell` filtrado por permissão; seletor de organização visível para o admin da plataforma (mesmo com uma única organização) e para quem tem mais de um vínculo.

---

## 5. Segurança

### 5.1 Achados da revisão final (subagente `code-reviewer`) — todos corrigidos

A revisão independente final encontrou **8 defeitos reais** na implementação de multi-tenancy. Cada um ganhou teste de regressão em `backend/tests/test_seguranca_revisao.py` (14 testes), **verificado revertendo a correção** (o teste falha com o bug e passa com o fix).

| # | Sev. | Achado | Impacto | Correção |
|---|---|---|---|---|
| S1 | **Crítico** | `PUT /api/usuarios/<id>/senha` não exigia `ADMIN_ORGANIZACAO` | Um `GERENTE` tomava conta da conta de um administrador da própria org | Exigido `ADMIN_ORGANIZACAO` (ou admin da plataforma) |
| S2 | **Crítico** | Senha é credencial **global** (tabela `usuario`) | Admin do tenant A redefinia a senha de usuário compartilhado e **tomava conta dele no tenant B** | Redefinição recusada (`409`) quando o alvo participa de outra organização ativa |
| S3 | **Alto** | `DELETE /api/usuarios/<id>` desligava `usuario.ativo` global | Escrita cross-tenant: derrubava o acesso nos **outros** tenants | Desativação **por organização** (vínculo + vínculos de fazenda) |
| S4 | **Alto** | Revogação de sessão era global | Um tenant derrubava as sessões do usuário nos outros tenants | `revogar_sessoes_do_usuario(..., organizacao_id=...)` — escopada |
| S5 | **Alto** | Rebaixar o **único** `ADMIN_ORGANIZACAO` não era bloqueado | Organização ficava sem administrador (lockout); `GERENTE` ainda podia rebaixar o admin | `_impedir_rebaixar_ultimo_admin()` + rebaixar admin exige `ADMIN_ORGANIZACAO` |
| S6 | **Médio** | `GET /api/organizacoes` exigia organização ativa | Admin da plataforma não conseguia **escolher** o tenant (deadlock) | Rota usa `@autenticado` + `_exigir_admin_plataforma()` (sem tenant) |
| S7 | **Médio** | `deve_trocar_senha` não era exigida pela API | Usuário operava sem trocar a senha | `requer_permissao` bloqueia rotas de negócio (`403` + `details.deve_trocar_senha`) |
| S8 | **Médio** | `/api/atribuicoes/responsaveis` expunha o e-mail de todos os usuários do tenant | Enumeração de dados de contato para quem não administra usuários | Payload mínimo: `id`, `nome`, `papel`, `fazendas` (sem e-mail) |

Achados adicionais tratados na mesma ronda: **produto cartesiano** em `status_qualidade_por_lote` (filtro de organização aplicado fora da subquery); **`filtro_organizacao()` falhava aberto** (agora *fail closed*); **normalização de e-mail inconsistente** (agora `lower()` no login e na unicidade); **path traversal no BFF** (rejeita `..`, `%2f` e valida que a URL normalizada continua sob `/api/`).

A sessão agora registra a organização com que está sendo usada (`sessao.organizacao_ativa_id`, atualizado quando o header muda) — é o que torna a revogação escopada confiável.

### 5.2 Higiene

- **Sem credencial padrão:** seed e CLI geram senhas aleatórias exibidas uma única vez; `deve_trocar_senha=True` para todos os usuários novos.
- **Sem segredo padrão em produção:** `SECRET_KEY` placeholder é rejeitado por `validate_production`.
- **Token nunca exposto ao JavaScript:** o BFF remove `data.token` do corpo; o banco guarda só o hash SHA-256; nada é logado.
- **Token de recuperação** devolvido no corpo apenas com a flag `EXPOR_TOKEN_RECUPERACAO` (só em `TestingConfig`).
- **Anti-CSRF** no BFF; `SameSite=Lax` + `HttpOnly` + `Secure` (produção).
- **Payload nunca escolhe o tenant** (`organizacao_id` é campo desconhecido → 400).
- **Recurso de outra organização responde 404** (não 403) — não revela existência.
- **Enumeração de contas:** login e recuperação de senha respondem sempre a mesma mensagem.
- **Erros sem vazamento interno:** stack trace e SQL ficam só no log.

### 5.3 Regras da API que valem para toda rota de negócio

1. Sessão válida + organização ativa + permissão.
2. Vínculo de fazenda concede apenas permissões de escopo FAZENDA.
3. Só `ADMIN_ORGANIZACAO` (ou plataforma) concede `ADMIN_ORGANIZACAO`.
4. A senha é global → só `ADMIN_ORGANIZACAO` redefine senha de terceiros; recusada se o usuário é compartilhado.
5. A desativação é por organização.
6. A organização não pode ficar sem administrador ativo.
7. Enquanto `deve_trocar_senha` estiver ativo, só `/api/auth/me` e `/api/auth/senha` respondem.

---

## 6. Qualidade

| Verificação | Comando | Resultado |
|---|---|---|
| Suíte backend | `poetry run pytest -q --no-cov` | **451 passed, 6 skipped** (172,70 s) |
| Concorrência (PostgreSQL 16) | `TEST_CONCURRENCY_DATABASE_URL=… poetry run pytest tests/test_concorrencia.py -q --no-cov` | **18 passed** (13,13 s) |
| Lint backend | `poetry run ruff check .` | All checks passed |
| Formatação backend | `poetry run black --check .` / `poetry run ruff format --check .` | 110 / 106 arquivos sem alterações |
| Tipos backend | `poetry run mypy app` | no issues found in 80 source files |
| Tipos frontend | `npx tsc --noEmit` | sem erros |
| Lint frontend | `npm run lint` | No ESLint warnings or errors |
| Build frontend | `npm run build` | OK — 21 rotas |
| E2E (Playwright) | `npm run test:e2e` | **4 passed** (30,3 s) — 2 contextos de browser isolados |
| Migration | ciclo upgrade → downgrade → upgrade (SQLite **e** PostgreSQL 16) | 0 drift; `foreign_key_check` limpo |

### 6.1 Distribuição da suíte (457 testes)

| Arquivo | Testes | Escopo |
|---|---|---|
| `test_api_fazendas_pomares.py` | 38 | Fazenda + Pomar |
| `test_api_lotes_inspecoes.py` | 44 | Lote + Inspeção |
| `test_api_clientes_pedidos.py` | 37 | Cliente + Pedido |
| `test_api_pagamentos_documentos.py` | 40 | Pagamento + Documento |
| `test_api_embalagens.py` | 29 | Embalagem |
| `test_api_embarques.py` | 33 | Embarque |
| `test_api_funcionarios.py` | 24 | Funcionário |
| `test_api_dashboard.py` | 9 | KPIs do dashboard |
| `test_api_erros.py` | 7 | Envelope de erro |
| `test_api_atribuicoes.py` | 20 | Atribuições (ciclo de vida, permissões, responsáveis elegíveis) |
| `test_auth.py` | 26 | Login, logout, sessão, troca e recuperação de senha |
| `test_rbac.py` | 25 | Matriz papel → permissão, anti-escalação, escopo de fazenda |
| `test_isolamento_tenant.py` | 14 | Isolamento entre organizações, vazamento de contexto |
| `test_cli_bootstrap.py` | 12 | CLI de bootstrap |
| `test_seguranca_revisao.py` | 14 | Regressão da revisão final de segurança |
| `test_concorrencia.py` | 18 | **Concorrência e isolamento multiusuário** — cenários A–G com threads reais e barreiras |
| `test_regressao_revisao.py` / `2` / `3` | 18 + 17 + 10 | Regressões das 3 rodadas anteriores |
| `test_seed.py` / `test_health.py` | 21 + 1 | Seed e health check |

**91** testes de segurança · **348** de domínio e regressões · **18** de
concorrência. Sem `skip` residual fora dos 6 testes que dependem de
`SELECT ... FOR UPDATE` (ignorados apenas no SQLite), sem `xfail`, sem `sleep`,
sem acesso a rede.

### 6.2 Revisões independentes

Quatro rodadas: 15 + 14 + 8 achados (revisões anteriores do projeto) e **8 achados** na revisão final de segurança — todos corrigidos e cobertos por teste de regressão.

---

## 7. Git

- **Branch:** `feat/auth-rbac-multitenancy`, criada a partir de `develop`.
- **Base:** `4189b43` (Merge pull request #6 from Kovatsug/Kovatsug-patch-1).
- **Nenhum commit, push, merge ou deploy foi executado.** Todo o trabalho está no *working tree*.
- **Working tree:** 67 arquivos modificados + 36 novos (não rastreados), entre código, migrations, testes e documentação.
- Arquivos auxiliares de validação (`_verifica_migracao.py`, `_verifica_drift.py`, `_ciclo_migracao.py`, `_smoke_migrado.py`, `_debug_atrib*.py`, `backend/tools/apply_permissions.py`) foram removidos; os bancos SQLite de teste em `%TEMP%` foram apagados.

Novos (não rastreados) — highlights:

```
backend/app/auth/                                (núcleo de segurança, 7 módulos)
backend/app/cli.py                               (CLI de bootstrap)
backend/app/models/{organizacao,papel,usuario,usuario_organizacao,
                    usuario_fazenda,usuario_plataforma,sessao,
                    inspecao_atribuicao}.py
backend/app/routes/{auth,usuarios,organizacoes,atribuicoes}.py
backend/app/services/{auth_service,usuario_service,
                      inspecao_atribuicao_service,bootstrap_service}.py
backend/migrations/versions/f3c8a1d27b40_multi_tenancy_rbac.py
backend/tests/{test_auth,test_rbac,test_isolamento_tenant,
               test_cli_bootstrap,test_api_atribuicoes,
               test_seguranca_revisao}.py
frontend/app/api/[...path]/route.ts              (BFF)
frontend/app/login/, frontend/app/primeiro-acesso/, frontend/app/(auth)/
frontend/app/(app)/admin/, frontend/app/(app)/atribuicoes/
frontend/components/auth/, frontend/contexts/, frontend/hooks/useAuth.ts
frontend/lib/permissions.ts, frontend/middleware.ts
```

Documentação atualizada: `docs/architecture.md` (reescrito: BFF, RBAC, escopo, CLI), `docs/API.md` (auth, usuários, organizações, atribuições + tabela de permissões por rota), `docs/DB_REVIEW.md` (nova seção multi-tenant/RLS + seção 3.9 sobre a `UNIQUE` redundante + seção 5 com o PostgreSQL validado), `docs/AUDITORIA_CONCORRENCIA_SESSOES.md` (auditoria de concorrência, sessões, cache e isolamento multiusuário), `docs/DEVELOPMENT_PROGRESS.md` (seções 1, 7, 9, 10 e encerramento), `README.md`, `backend/README.md`, `frontend/README.md`.

---

## 8. Próximos passos

### Bloqueadores (exigem ação humana)

1. **Aplicar as migrations no PostgreSQL real** — o banco remoto está em `6625e26bd78c` e precisa de `b7d3f9c21a04` + `f3c8a1d27b40` + `c4d5e6f7a8b9`. O caminho de DDL **já foi executado** num PostgreSQL 16 descartável (0 drift, ciclo completo); falta o *staging* com backup e dados reais.
2. **Revisar o `DATABASE_URL` do Supabase** — o pooler transacional precisa de `?pgbouncer=true` para o psycopg3.
3. **Criar os primeiros administradores em produção** com a CLI (`admin-plataforma`, `admin-organizacao`) — não há senha padrão nem usuário seedado em produção.
4. **Definir as variáveis de ambiente de deploy** — `BACKEND_URL` (Vercel), `FLASK_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `FRONTEND_URL` (Render/Railway).
5. **Commitar** — nada foi commitado; revisar o diff e abrir o PR a partir de `feat/auth-rbac-multitenancy`.

### Decisões de produto pendentes

6. **RLS como camada futura** — exige um role de aplicação **sem** `BYPASSRLS` (o role `postgres` do Supabase ignora as políticas).
7. **E-mail real de recuperação de senha** — hoje o token é devolvido no corpo da resposta, exposto apenas com a flag `EXPOR_TOKEN_RECUPERACAO` (só em testes).
8. **Senha por organização** (opcional) — hoje a senha é global; a alternativa é `usuario_organizacao.senha_hash`, o que exigiria nova migration e revisão do fluxo de login. A implementação atual mitiga o risco bloqueando a redefinição para usuários compartilhados.

### Melhorias não bloqueantes

9. Auditoria de acessos (log de quem fez o quê, por tenant).
10. 2FA e notificação de atribuição (e-mail/push).
11. Ampliar o E2E — hoje há 4 cenários de isolamento multi-tenant com dois contextos de browser (`frontend/e2e/isolamento.spec.ts`); faltam os fluxos de CRUD (criar/editar/excluir) no browser.
12. `usuario.email` case-sensitive — auditoria de dados antes de criar índice funcional (`UNIQUE (lower(email))`).
13. Cookie `exportacate_org` compartilhado entre abas do mesmo navegador — decisão de produto.
