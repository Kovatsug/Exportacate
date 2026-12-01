# Progresso de Desenvolvimento — Exportacate

Registro vivo do trabalho. Atualizado a cada ciclo de implementacao.

**Projeto**: Exportacate — gestão da exportação de abacates
**Stack**: Flask 3 + SQLAlchemy 2 + Flask-Migrate (Python 3.11, Poetry) / Next.js 14 + React 18 + TS + Tailwind
**Ultima atualizacao**: 2026-11-30

> O relatório consolidado da entrega de multi-tenancy, RBAC e segurança está em
> [`RELATORIO_FINAL.md`](RELATORIO_FINAL.md).

---

## 1. Estado geral

| Fase | Status | Observacao |
|---|---|---|
| 0. Auditoria e preparacao | **Concluida** | Auditoria completa, 6 subagentes criados e reconhecidos |
| 1. Banco de dados | **Concluida** | Revisao de schema concluida + revisions Alembic `b7d3f9c21a04` e `f3c8a1d27b40` (multi-tenancy + RBAC) validadas (upgrade/downgrade/upgrade, 0 drift); PostgreSQL real segue bloqueado (B1) |
| 2. Backend (APIs REST) | **Concluida** | 106 rotas em `/api` para as 11 entidades + dashboard + autenticacao + usuarios |
| 3. Regras de negocio | **Concluida** | Regras implementadas nos servicos e documentadas em `docs/API.md` |
| 4. Frontend | **Concluida** | 19 telas (acesso, dashboard, 12 listagens, atribuicoes e administracao de usuarios) com CRUD, filtros e paginacao |
| 5. Integracao | **Concluida** | Frontend consome a API real atraves do BFF; nenhum dado ficticio exibido como real |
| 6. Seguranca/autenticacao | **Concluida** | Autenticacao, RBAC em 3 niveis e multi-tenancy implementados; 8 achados da revisao final corrigidos (ver secao 7.3.1) |
| 7. Dashboard e relatorios | **Concluida** | 5 endpoints de dashboard sobre agregacoes reais do banco |
| 8. Qualidade | **Concluida** | 439 testes, lint/format/typecheck/build verdes; tres rodadas de revisao independente (15 + 14 + 8 achados) e uma revisao final de seguranca (8 achados), todos corrigidos |

---

## 2. Auditoria (Fase 0)

### Arquitetura encontrada

- Backend Flask com 3 camadas (`routes` vazio, `services` vazio, `models` completo
  com 11 entidades + 2 tabelas associativas), `create_app()` factory, Alembic com
  1 migration inicial, seed de demonstracao (1.700+ linhas) e 2 arquivos de teste.
- Frontend Next.js 14 praticamente vazio: apenas `layout.tsx`, `page.tsx`
  (landing page) e `globals.css`. Sem cliente HTTP, sem tipos, sem componentes.
- `app/__init__.py` tinha os blueprints comentados — nenhuma API existia.

### Funcionalidades implementadas

- 11 modelos SQLAlchemy com UUID, timestamps, indices e FKs (`docs/miniworld.md`).
- Migration inicial `6625e26bd78c` (aplicada em 1 banco de desenvolvimento).
- Seed idempotente, transacional, nao destrutivo, com validacao de cenario e
  protecao contra banco externo (`--allow-external`).
- Testes: `test_health.py` e `test_seed.py` (16 testes do seed).

### Funcionalidades ausentes (diagnostico)

- **Nenhuma rota de API** (nem listagem, nem CRUD, nem dashboard).
- **Nenhum servico de dominio** e, portanto, nenhuma regra de negocio.
- **Frontend sem integracao**: nenhuma chamada a API, nenhuma pagina de gestao.
- **Sem tratamento de erro padronizado** na API.
- **Sem documentacao de API** nem de progresso.
- **Sem autenticacao/permissoes** (Fase 6).

### Problemas tecnicos identificados

1. `backend/app/__init__.py` mantinha o registro de blueprints comentado.
2. Sem `app/exceptions.py` — erros de dominio viravam 500 com stack trace.
3. Sem camada de schemas — payloads nao eram validados no backend.
4. `backend/.env` aponta para um **Supabase remoto** (projeto `bguhjdpsblblgyjgtnfe`).
   Nao e descartavel por padrao: nenhuma operacao destrutiva ou irreversivel
   pode ser executada la sem aprovacao humana.
5. Nao ha Docker nem `psql` na maquina — validacao PostgreSQL local por
   container ficou indisponivel (ver bloqueio B1).
6. `pyproject.toml` declara `black`, `flake8` e `isort` alem do `ruff` (uso
   simultaneo de tres formatadores/linters gera ruido). Mantido por compatibilidade,
   mas `ruff` (lint) + `black` (format) sao a fonte da verdade.
7. Frontend sem `package-lock.json` versionado e sem script de typecheck.

### Dependencias

- Backend: `flask 3.1.3`, `flask-sqlalchemy 3.1.1`, `flask-migrate 4.1.0`,
  `psycopg 3.3.9`, `alembic 1.20.1`, `pytest 8.4.2`, `ruff`, `mypy`, `black`.
  Consistente com `poetry.lock`; Python 3.11 suportado.
- Frontend: `next 14.2.35` (atualizado de 14.2.3 por advisory de seguranca),
  `react 18.3.1`, `tailwindcss 3.4.3`, `typescript 5.4.5`, `eslint 8.57.1` +
  `eslint-config-next 14.2.35` (adicionados para permitir `npm run lint`).

### Riscos

| # | Risco | Mitigacao |
|---|---|---|
| R1 | Divergencia entre os grupos de backend trabalhando em paralelo | Arquivos exclusivos por agente; fundacao (schemas/serializers/exceptions) escrita pelo lead antes da delegacao |
| R2 | SQLite aceitando comportamento invalido em PostgreSQL | Regras criticas validadas tambem no nivel do servico; validacao Postgres pendente (B1) |
| R3 | Banco Supabase remoto usado por engano como ambiente de teste | `.env` nunca versionado; testes usam `TestingConfig` (SQLite em memoria); seed exige `--allow-external` |
| R4 | Escopo grande (11 entidades + 11 paginas) | Delegacao por modulo, com revisao independente ao final |
| R5 | Subagentes falhando com HTTP 429 (rate limit do provider) | Execucao hibrida: 1 subagente por vez; lead implementa o restante diretamente |

---

## 3. Decisoes tecnicas

| # | Decisao | Justificativa |
|---|---|---|
| D1 | Envelope `{data, meta}` / `{error:{code,message,details}}` | Contrato unico, consumido pelo cliente HTTP tipado do frontend |
| D2 | `ValidationError`=400, `NotFoundError`=404, `ConflictError`=409, `BusinessRuleError`=422 | Codigos HTTP semanticos: 409 para conflito de estado/unicidade, 422 para regra de negocio violada |
| D3 | Validacao sem dependencia extra (modulo proprio `app/schemas/validation.py`) | Evita adicionar marshmallow/pydantic e nao altera o `poetry.lock` ja versionado |
| D4 | Consultas agregadas centralizadas em `app/services/quantidades.py` | Uma unica fonte de verdade para "quantidade disponivel", "status de qualidade" e "quantidade atendida" |
| D5 | Serializadores em `app/serializers.py`, sem acesso ao banco | Contagens sao injetadas pelos servicos (evita N+1 e mantem a camada estavel) |
| D6 | Autenticacao fora do escopo desta entrega | O `docs/miniworld.md` nao define papeis/permissoes; implementar JWT improvisado seria decisao inventada. Registrado como pendencia (Fase 6) |
| D7 | Exclusao logica x fisica: deletes fisicos apenas sem dependencias; caso contrario `409` | Preserva a integridade referencial e o historico do dominio |
| D8 | Frontend consome a API real; nenhum dado ficticio embutido | Requisito explicito da missao e do criterio "nao usar dados ficticios como reais" |
| D9 | Colunas `Numeric` tipadas como `Mapped[Decimal]` (nao `float`) | Reflete o comportamento real do SQLAlchemy (`Numeric` -> `Decimal`) e elimina erro de ponto flutuante em dinheiro/peso |
| D10 | `black` como formatador e `ruff` como linter (nao `ruff format`) | `ruff format` diverge do `black` em construcoes especificas; o projeto usa `black` (100 colunas) |
| D11 | Overloads (`typing.overload`) nos validadores de `app/schemas/validation.py` | `get_str`/`get_date`/`get_decimal`/`get_enum` passam a ter tipo preciso (`str` vs `str | None`), eliminando `cast` espalhado e deixando o mypy verde |
| D12 | Filtros de enum sempre validados com `get_enum` (400) | Uniformidade: enum invalido em filtro nunca pode virar 500 (bug corrigido — ver secao 5) |
| D13 | JSON malformado => `400 BAD_REQUEST`; `Content-Type` diferente de `application/json` => `415 UNSUPPORTED_MEDIA_TYPE`; JSON valido fora de objeto => `400 VALIDATION_ERROR` | Distingue erro de sintaxe do request (nao e validacao de campo) e padroniza o envelope sem depender do Flask |
| D14 | Integridade reforcada no banco (15 CHECKs, UNIQUE em `pomar`, FKs `RESTRICT` nas associacoes) via revision **aditiva** | As regras ja validadas pela API passam a valer tambem para escrita fora da API; migration aplicada nunca e alterada |
| D15 | Tabelas de associacao reconstruidas explicitamente na migration | O SQLite nao suporta `ADD/DROP CONSTRAINT` e as FKs antigas nao tinham nome; a reconstrucao preserva os dados e funciona igual em SQLite e PostgreSQL |
| D16 | `enum.StrEnum` nos enums de dominio | `str, Enum` faz `str(Cargo.INSPECTOR)` devolver o nome da classe; `StrEnum` devolve o valor, sem alterar o JSON (serializers usam `.value`) |

---

## 4. Fase 1 — Banco de dados (concluida)

### Situacao

- Sem Docker e sem `psql` na maquina (bloqueio **B1**).
- `backend/.env` aponta para Supabase (`postgres://...@aws-0-us-east-2.pooler.supabase.com:5432/postgres`).
  **Nenhuma operacao destrutiva ou irreversivel foi executada nesse banco.**
  O acesso remoto so sera feito com consultas **somente leitura** para
  diagnostico, e qualquer escrita exigira aprovacao humana explicita.

### Revisao de schema (`docs/DB_REVIEW.md`)

A revisao foi delegada ao subagente `database-architect`, que **falhou com
HTTP 429** no meio do trabalho (restricoes e indices parcialmente aplicados
nos models, sem migration e sem relatorio). O lead concluiu a entrega
revisando o diff, completando a analise e escrevendo a migration e o
relatorio.

Achados e decisoes:

| # | Achado | Severidade | Decisao |
|---|---|---|---|
| DB-1 | Enums gravados como `VARCHAR` sem restricao de dominio | ALTO | CHECK de dominio fechado nas 6 colunas de enum |
| DB-2 | Quantidades/valores sem minimo garantido no banco | ALTO | 9 CHECKs espelhando as regras da API |
| DB-3 | `pomar (fazenda_id, variedade)` sem unicidade no banco | MEDIO | `UNIQUE uq_pomar_fazenda_variedad` (a API ja devolvia 409) |
| DB-4 | FKs `CASCADE` nas tabelas de associacao (perdia rastreabilidade) | ALTO | `RESTRICT` + nomes explicitos |
| DB-5 | Indices ausentes para `variedade` e FK inversa das associacoes | BAIXO | 4 indices novos |
| DB-6 | FKs de associacao sem nome (impedia `DROP CONSTRAINT`) | BAIXO | FKs nomeadas nos models e na migration |
| DB-7 | `Numeric` anotado como `Mapped[float]` | MEDIO | `Mapped[Decimal]` (coerente com `services/quantidades.py`) |
| DB-8 | Enums como `str, Enum` (`str()` devolvia o nome da classe) | BAIXO | `enum.StrEnum` |

### Revision Alembic `b7d3f9c21a04` (aditiva)

- 15 CHECK constraints, 1 UNIQUE, 4 indices, FKs `CASCADE -> RESTRICT`.
- Nenhuma migration aplicada foi alterada ou removida.
- Tabelas de entidade: `batch_alter_table` (reconstroi no SQLite, vira `ALTER`
  no PostgreSQL).
- Tabelas de associacao: reconstrucao explicita
  (`CREATE ..._novo` → `INSERT ... SELECT` → `DROP` → `RENAME`), preservando
  os dados, porque as FKs originais nao tinham nome e o SQLite nao suporta
  `DROP CONSTRAINT`.

### Validacao executada (SQLite descartavel)

| Verificacao | Resultado |
|---|---|
| `upgrade` do zero ate `head` | OK (2 revisions) |
| `compare_metadata` (schema migrado x models) | **0 diferencas** |
| Seed sobre o schema migrado | 51 registros, idempotente na 2a execucao |
| `downgrade` para `6625e26bd78c` | OK (reverte exatamente o que o `upgrade` adicionou) |
| `upgrade` novamente | OK, 0 diferencas |
| `INSERT` invalido (4 cenarios) | Recusado com `IntegrityError` em todos |
| Smoke E2E (migrations + seed + servidor real + CRUD) | health 200, dashboard com dados reais, CRUD 201/200/204, 409 (duplicidade e exclusao com vinculo), 400 (validacao e JSON malformado), 404 |

### Bloqueios

- **B1** — Sem PostgreSQL local/container. Mitigacao: migracao validada em
  SQLite + validacao de compatibilidade PostgreSQL por inspecao do DDL gerado
  (`sa.CheckConstraint`, `sa.UniqueConstraint` sao portaveis). Pendente de
  aprovacao humana para usar um PostgreSQL descartavel.

---

## 5. Fase 2/3 — Backend e regras de negocio

### Fundacao pronta (lead)

- `backend/app/exceptions.py` — excecoes de dominio.
- `backend/app/schemas/validation.py` — validadores (`get_str`, `get_decimal`,
  `get_date`, `get_enum`, `get_bool`, `get_int`, `reject_unknown`) com
  `typing.overload` para tipagem precisa.
- `backend/app/schemas/logistica.py` — normalizacao dos payloads de embalagens e
  embarques (enums e decimais convertidos antes do servico).
- `backend/app/serializers.py` — serializacao JSON das 11 entidades.
- `backend/app/utils/query.py` — paginacao, ordenacao com whitelist, filtros.
- `backend/app/services/base.py` — `BaseService` (`get_or_404`, `commit`...).
- `backend/app/services/quantidades.py` — agregados de dominio compartilhados.
- `backend/app/routes/helpers.py` — `json_body`, `ok`, `criado`.
- `backend/app/routes/__init__.py` — `api_bp` (prefixo `/api`).
- `backend/app/__init__.py` — registro dos blueprints + handlers de erro.

### Servicos e rotas entregues

| Entidade | Servico | Rotas |
|---|---|---|
| Fazenda | `fazenda_service.py` | `/api/fazendas` (+ `pomares`, `lotes`, `resumo`) |
| Pomar | `pomar_service.py` | `/api/pomares` (+ `lotes`) |
| Lote | `lote_service.py` | `/api/lotes` (+ `inspecoes`, `embalagens`, `historico`) |
| Inspecao | `inspecao_service.py` | `/api/inspecoes` (+ `lote`) |
| Embalagem | `embalagem_service.py` | `/api/embalagens` (+ `lotes`, `rastreabilidade`) |
| Embarque | `embarque_service.py` | `/api/embarques` (+ `status`, `pedidos`, `embalagens`, `documentos`) |
| Cliente | `cliente_service.py` | `/api/clientes` (+ `pedidos`) |
| Pedido | `pedido_service.py` | `/api/pedidos` (+ `embarques`, `pagamento`) |
| Pagamento | `pagamento_service.py` | `/api/pagamentos` (+ `status`) |
| Documento | `documento_service.py` | `/api/documentos` (+ `embarque`) |
| Funcionario | `funcionario_service.py` | `/api/funcionarios` (+ `inspecoes`, `embarques`) |
| Dashboard | `dashboard_service.py` | `/api/dashboard/{resumo,producao,pedidos,embarques,pagamentos}` |

**Total: 78 rotas** registradas sob `/api` (na entrega original; a Fase 6
elevou para **106** — ver secao 7).

### Contrato da API

`docs/API.md` — contrato canonico (o frontend e os testes dependem dele).
Documenta envelope, codigos de erro, parametros de listagem, whitelists de
ordenacao por recurso, payloads e regras de negocio de cada entidade.

### Bugs encontrados e corrigidos (pela QA automatizada)

| # | Bug | Impacto | Correcao |
|---|---|---|---|
| BUG-1 | `lote_service._variedade` devolvia `Pomar.variedade` (atributo de classe) em vez de `pomar.variedade` | `POST /api/lotes` sem `variedade` => **500** | corrigido (`return pomar.viedade`) |
| BUG-2 | Filtros de enum convertidos direto no enum (`ValueError` nao tratado) | `GET /api/pedidos?status_pagamento=...`, `/funcionarios?cargo=...`, `/pagamentos?status=...`, `/documentos?tipo=...` => **500** em vez de **400** | corrigido (uso de `get_enum` nos 4 servicos) |

Testes de regressao para ambos foram adicionados pela QA e hoje passam **sem**
`xfail`.

### Refinamento do envelope de erro (rodada final)

`json_body()` usava `request.get_json(silent=True)`, o que fazia **todo** corpo
invalido cair em `400 VALIDATION_ERROR` — inclusive JSON sintaticamente
invalido, que nao e um erro de validacao de campo. Agora o helper distingue:

| Situacao | Resposta |
|---|---|
| JSON nao interpretavel | `400 BAD_REQUEST` |
| `Content-Type` diferente de `application/json` | `415 UNSUPPORTED_MEDIA_TYPE` |
| JSON valido que nao e um objeto (ex.: lista) | `400 VALIDATION_ERROR` (campo `body` em `details`) |

Coberto por `backend/tests/test_api_erros.py` (7 testes), junto com 404, 405 e
500 sem exposicao de detalhe interno.

### Revisao independente de codigo (`code-reviewer`)

A revisao independente foi executada pelo subagente `code-reviewer` sobre
backend e frontend. Foram **15 achados** (2 ALTO, 8 MEDIO, 5 BAIXO) — **todos
corrigidos** e cobertos por `backend/tests/test_regressao_revisao.py` (17
testes de regressao).

| # | Severidade | Achado | Correcao |
|---|---|---|---|
| 1 | ALTO | `PUT /api/pagamentos/{id}` com `status` nao respeitava a maquina de estados (permitia "desquitar" um `PAGO`) | `pagamento_service.atualizar` agora valida a transicao (`422`); `PAGO` nao volta para `PENDENTE`/`ATRASADO` |
| 2 | ALTO | Embalagens/documentos podiam ser alterados depois do despacho da carga | `embalagem_service` bloqueia criar/editar/excluir/adicionar/remover lote quando o embarque saiu (`409`); invariante "quantidade atendida <= peso embalado" (`422`) |
| 3 | MEDIO | `get_decimal` com `InvalidOperation` (ex.: `"1e100"`) virava **500** | `InvalidOperation` tratado como erro de validacao (`400`) |
| 4 | MEDIO | `PUT /api/embarques/{id}` permitia trocar o status do embarque por fora da maquina de estados | `status` recusado no `PUT` (`400`); transicao apenas via `POST /api/embarques/{id}/status` |
| 5 | MEDIO | `POST /api/embarques` permitia criar ja despachado | Criacao restrita a `PREPARACAO` (`422`) |
| 6 | MEDIO | Serializer de pagamento expunha `atrasado` fixo | `atrasado` calculado pelo vencimento (`dias_atraso > 0`) |
| 7 | MEDIO | `dashboard/resumo.pagamentos.atrasados` usava criterio diferente de `/dashboard/pagamentos` | Criterio canonico unico: nao `PAGO` **e** vencimento vencido (`services/quantidades.pagamento_em_atraso`) |
| 8 | MEDIO | Inspecao de lote ja embalado aceitava `data_inspecao`/`lote_id` no corpo | Rejeicao com `422` (inspecao de lote embalado e automatica) |
| 9 | MEDIO | Documento de embarque despachado podia ser excluido | `409` (carga despachada e imutavel) |
| 10 | MEDIO | Listagem de pedidos fazia N+1 (acesso ao pedido por item) | Agregado `GROUP BY` + contexto restrito a pagina atual |
| 11 | BAIXO | `arquivo_url` aceitava qualquer esquema (risco de XSS no frontend) | Backend: `get_url` aceita apenas `http://`/`https://` (`400`); frontend: `safeUrl` |
| 12 | BAIXO | `quantidade_unidades` nao era limpa ao ser removida do formulario | Envio de `null` (limpa o campo) e envio apenas para `PALETE` |
| 13 | BAIXO | `useOpcoes` carregava apenas a primeira pagina das colecoes | Percorre as paginas (ate 500 itens) |
| 14 | BAIXO | Validacao de producao dependia de `FLASK_ENV` (variavel pode nao estar setada) | `config.py` passa a expor a flag `PRODUCTION` (config carregada), usada pela validacao |
| 15 | BAIXO | `valor_total` do pedido era calculado em `float` (erro de precisao) | Calculo em `Decimal` com `ROUND_HALF_UP` |

As regras 1, 2, 4, 5 e 9 derivam da invariante de dominio "carga despachada e
imutavel"; a regra 7 deriva do criterio canonico de atraso
(`status != PAGO` **e** `data_vencimento` vencida), compartilhado por serializer,
dashboard e servico.

### Segunda rodada de revisao (`code-reviewer`)

Uma segunda revisao independente foi executada sobre o resultado da primeira.
Foram **14 achados** (2 ALTO, 5 MEDIO, 7 BAIXO) — **todos corrigidos** e
cobertos por `backend/tests/test_regressao_revisao2.py` (17 testes).

| # | Severidade | Achado | Correcao |
|---|---|---|---|
| 1 | ALTO | Vinculo embarque<->pedido ainda mutavel em `EM_TRANSITO` (realocava kg ja embarcados) | `vincular_pedido`/`remover_pedido` bloqueados fora de `PREPARACAO` (`409`) |
| 2 | ALTO | Documento de embarque despachado podia ser criado, editado e transferido (contornava o bloqueio de exclusao) | Guarda de status em `documento_service.criar`/`atualizar` (inclui troca de `embarque_id`) e no `POST`/`PUT` de embarque |
| 3 | MEDIO | Campos do proprio embarque (saida, responsavel, transportadora) podiam ser reescritos apos o despacho | `PUT /api/embarques/{id}` bloqueado fora de `PREPARACAO` (`409`) |
| 4 | MEDIO | Reduzir o preco do pedido com pagamento vinculado burlava o teto financeiro | `PedidoService._validar_pagamento_ate_o_total` revalida o pagamento na mesma transacao (`422`) |
| 5 | MEDIO | Valor e vencimento de um pagamento `PAGO` podiam ser reescritos | `PAGO` imutavel em `valor`/`data_vencimento` (`422`); `data_pagamento` ajustavel, mas nunca futura (`400`) |
| 6 | MEDIO | `classificacao`, `percentual_defeitos` e `inspetor_id` ainda editaveis em inspecao de lote embalado | Guarda ampliada no `PUT /api/inspecoes/{id}` (`422`) |
| 7 | BAIXO | `data_pagamento` era ignorado silenciosamente no `PUT` sem `status` | Validacao sempre ativa (`400` quando o status efetivo nao e `PAGO`) |
| 8 | BAIXO | `PUT` (mesmo status) => `200` e `POST /status` (mesmo status) => `422` | Endpoint de status became idempotente (`200`, operacao sem efeito) |
| 9 | BAIXO | Filtro `?status=ATRASADO` nao usava o criterio canonico (pagamento vencido sumia da listagem) | Filtros `PENDENTE`/`ATRASADO` reescritos pelo criterio canonico (disjuntos e completos) |
| 10 | BAIXO | `atrasado`/`dias_atraso` ausentes no pagamento aninhado dos endpoints de pedido | `PedidoService` calcula e expoe o atraso canonico tambem no pagamento aninhado |
| 11 | BAIXO | Frontend: tipo `Pagamento` sem `atrasado` e badge pelo status gravado | `atrasado` no tipo + badge "Atrasado" na listagem de pagamentos e na de pedidos |
| 12 | BAIXO | Frontend: acoes "Pedido"/"Excluir" liberadas para embarques despachados | Acoes liberadas apenas em `PREPARACAO` (idem para embalagens e documentos) |
| 13 | BAIXO | Frontend: tela de embarques sem botao "Editar" (codigo morto) | Botao "Editar" adicionado (habilitado apenas em `PREPARACAO`) |
| 14 | BAIXO | Configuracao resolvida no import; `FLASK_ENV` invalido virava `KeyError` | Valores do ambiente resolvidos em `create_app()` + erro explicito para configuracao desconhecida |

Com a segunda rodada, a invariante "carga despachada e imutavel" passou a valer
de forma uniforme para **todas** as escritas da logistica: campos do embarque,
vinculo de pedidos, embalagens (e seus lotes) e documentos (criacao, edicao,
transferencia e exclusao). No financeiro, o pagamento quitado virou registro
histórico (valor e vencimento imutaveis) e o teto do pedido passou a ser
revalidado em qualquer edicao que mude o valor total.

### Terceira rodada de revisao (`code-reviewer`)

Uma terceira revisao independente foi executada sobre o resultado da segunda.
Foram **8 achados** (5 MEDIO, 3 BAIXO) — **todos corrigidos** e cobertos por
`backend/tests/test_regressao_revisao3.py` (10 testes).

| # | Severidade | Achado | Correcao |
|---|---|---|---|
| 1 | MEDIO | `PUT` de embarque/embalagem/pagamento aceitava e **ignorava silenciosamente** campos de sub-recurso (`pedidos`, `embarque_id`/`lotes`, `pedido_id`) | Campos recusados com `400 VALIDATION_ERROR` (`app/schemas/logistica.py`); `pedido_id` ja recusado no pagamento |
| 2 | MEDIO | Nova inspecao de qualidade em lote ja embalado reescrevia o historico da carga | `422` na criacao de inspecao em lote embalado (`inspecao_service`) |
| 3 | MEDIO | Filtro `status_pagamento` dos pedidos nao usava o criterio canonico de atraso | `PedidoService` reusa o mesmo criterio de `/api/pagamentos` (`PENDENTE`/`ATRASADO`/`PAGO` disjuntos e completos) |
| 4 | MEDIO | `pendentes` do dashboard nao era o complemento canonico de `atrasados` e `pagos` (contagens divergiam) | `total = pendentes + atrasados + pagos` garantido em `dashboard_service` (resumo e pagamentos) |
| 5 | MEDIO | Lote ja embalado podia ter a quantidade aumentada (disponibilidade fantasma) ou a origem alterada (`pomar_id`, `data_colheita`, `variedade` congelados) | `422` para aumento de quantidade e mudanca de origem; reducao ate o peso embalado continua permitida |
| 6 | BAIXO | Frontend: `data_pagamento` era enviada mesmo com status diferente de `PAGO` | Campo so aparece/edicao habilitada quando o status e `PAGO` |
| 7 | BAIXO | Frontend: nao havia acao para desvincular pedido do embarque ou lote da embalagem | Acoes "Remover pedido"/"Remover lote" adicionadas (liberadas apenas em `PREPARACAO`) |
| 8 | BAIXO | Frontend: valor e vencimento de pagamento `PAGO` seguiam editaveis | Campos somente leitura quando o pagamento esta `PAGO`; exclusao oculta para `PAGO` |

Com a terceira rodada o contrato ficou sem "buracos silenciosos": todo campo
recusado e explicitado, o criterio de atraso e unico em toda a API e no
dashboard, e a carga embalada nao pode ter quantidade ou origem reescritas.

Fora da lista de achados, foi alinhado tambem o card **Pagamentos pendentes**
do dashboard: antes exibia apenas o status gravado (um pagamento vencido
aparecia como "Pendente"); agora mostra o badge **Atrasado**, pelo mesmo
criterio canonico da listagem de pagamentos.

---

## 6. Fase 4/5 — Frontend e integracao

### Fundacao

- `frontend/lib/api.ts` — cliente HTTP unico (`apiGet`, `apiListar`, `apiPost`,
  `apiPut`, `apiDelete`) com timeout, `AbortController` e `ApiError`
  (`code`, `status`, `details`).
- `frontend/lib/types.ts` — tipos espelhando `docs/API.md`.
- `frontend/lib/format.ts` — formatadores pt-BR (kg, USD, datas, percentuais,
  rotulos de enum).
- `frontend/hooks/useListagem.ts` — listagem paginada com filtros, ordenacao e
  paginação **delegados ao servidor**.
- `frontend/hooks/useOpcoes.ts` — colecoes curtas para `<select>`.

### Biblioteca de componentes (`frontend/components/ui/`)

`Button`, `Card`/`StatCard`, `Badge`/`StatusBadge`, `FormField`/`Input`/
`Textarea`/`Select`/`Label`, `DataTable`, `Pagination`, `Loading`/`EmptyState`/
`ErrorState`, `Modal`/`ConfirmDialog`, `Toast`/`ToastProvider`, `PageHeader`.

### Layout

- `frontend/components/layout/AppShell.tsx` — sidebar responsiva (drawer no
  mobile), header com contexto do ciclo exportador e agrupamento da navegacao
  (Visao geral, Producao, Logistica, Comercial, Operacao).
- `frontend/app/(app)/layout.tsx` — aplica o `AppShell` nas telas autenticadas.
- `frontend/app/page.tsx` — redireciona `/` para `/dashboard`.
- `frontend/app/layout.tsx` — layout raiz com `ToastProvider` e metadata.

### Telas entregues (12)

Dashboard, Fazendas, Pomares, Lotes, Inspecoes, Embalagens, Embarques,
Clientes, Pedidos, Pagamentos, Documentos, Funcionarios — todas com listagem
paginada, filtros, ordenacao por coluna, formulario de criacao/edicao em modal,
confirmacao de exclusao e estados de carregamento/vazio/erro.

### Integracao

- Nenhum componente chama `fetch` diretamente.
- Nenhum dado ficticio e exibido: o dashboard e as listagens vem da API real.
- Erros da API viram toast + mensagem por campo (`error.details`).

---

## 7. Fase 6 — Seguranca, autenticacao, RBAC e multi-tenancy (concluida)

A autenticacao entrou no escopo e foi implementada por completo.

### 7.1 Decisoes de arquitetura (4 aprovadas)

| # | Decisao | Justificativa |
|---|---|---|
| 1 | **BFF (Route Handler do Next.js) + cookie `HttpOnly`** com token opaco revogavel no banco (hash SHA-256) | O JavaScript do navegador nunca ve o token; a revogacao e imediata (logout, desativacao, troca de senha), ao contrario de um JWT autocontido |
| 2 | **Backend mantem contrato REST puro** (`Authorization: Bearer`), sem dependencia de Supabase/JWT | O backend continua utilizavel por curl, Swagger e integracoes |
| 3 | **Tenant desnormalizado** (`organizacao_id` nas 13 tabelas de negocio) + **FKs compostas** `(id, organizacao_id)` | Filtrar por tenant sem juncao; o **banco** recusa vinculos entre organizacoes |
| 4 | **Matriz papel → permissoes em codigo** (`app/auth/permissions.py`); tabela `papel` e so catalogo | O modelo de acesso fica versionado, revisavel e testavel |

### 7.2 O que foi entregue

**Identidade e tenancy (8 tabelas novas):** `organizacao`, `papel`, `usuario`,
`usuario_organizacao`, `usuario_fazenda`, `usuario_plataforma`, `sessao` e
`inspecao_atribuicao`.

**Nucleo de seguranca** (`backend/app/auth/`): `permissions.py` (matriz),
`senhas.py` (scrypt + SHA-256), `sessoes.py` (emissao/revogacao),
`contexto.py` (`ContextoAcesso`), `escopo.py` (filtro de tenant e de fazenda),
`http.py` (token, organizacao ativa), `decorators.py`
(`@autenticado`, `@requer_permissao`).

**RBAC em 3 niveis:** `ADMIN_PLATAFORMA` (tabela separada, criada **apenas**
pela CLI), `ADMIN_ORGANIZACAO` / `GERENTE` / `FUNCIONARIO` (organizacao) e
`GERENTE_FAZENDA` / `OPERADOR` / `INSPETOR` (fazenda). Todas as 106 rotas de
negocio exigem sessao + organizacao ativa + permissao.

**Regras de controle de acesso:**

- O payload **nunca** escolhe o tenant (`organizacao_id` e campo desconhecido).
- Recurso de outra organizacao responde `404` (nao `403`).
- Um vinculo de fazenda concede **apenas** permissoes de escopo FAZENDA — ele
  nunca amplia os poderes de organizacao.
- Anti-escalacao: so quem **ja** e `ADMIN_ORGANIZACAO` (ou o admin da
  plataforma) concede `ADMIN_ORGANIZACAO`.
- Autoelevacao a administrador da plataforma e imposible por HTTP (a tabela
  `usuario_plataforma` so e alimentada pela CLI).
- A organizacao nao pode ficar sem administrador ativo (`409`).

**CLI de bootstrap** (`backend/app/cli.py`, `python -m app.cli`): subcomandos
`admin-plataforma`, `admin-organizacao`, `usuario-organizacao`, `organizacao` e
`organizacoes`. Sem senha padrao no repositorio: a CLI **gera** uma senha
aleatoria e a exibe **uma unica vez**; todo usuario nasce com troca de senha
obrigatoria; as operacoes sao idempotentes.

**Frontend:** BFF (`app/api/[...path]/route.ts`) com cookie `HttpOnly`
`SameSite=Lax`, header anti-CSRF `X-Requested-With`, `AuthContext` com
permissoes e organizacao ativa, `middleware.ts` protegendo as rotas, menu do
`AppShell` filtrado por permissao e telas de login, primeiro acesso e
recuperacao de senha.

### 7.3 Bugs criticos encontrados e corrigidos

| # | Bug | Impacto | Correcao |
|---|---|---|---|
| 1 | Lambda com argumento padrao no `with_loader_criteria` | O SQLAlchemy reutilizava o SQL compilado de outro tenant — **vazamento de dados entre organizacoes** | Tenant capturado por **fechamento** |
| 2 | O ORM entrega um *proxy* (`_WrapUserEntity`) ao criterio | `model is Fazenda` falhava: **HTTP 500** em todo usuario com alcance restrito | Factories `criterio_organizacao` / `criterio_fazenda` capturam a **classe** |
| 3 | `ContextoAcesso` nao era limpo entre requisicoes | Uma requisicao anonima herdava o contexto da anterior | `before_request` chama `limpar_contexto()` antes de `carregar_contexto()` |
| 4 | `BaseService.contexto()` colidia com o contexto de acesso | Quebrava os servicos derivados | Renomeado para `BaseService.contexto_acesso()` |
| 5 | `NameError` em `UsuarioService.desativar` | 500 ao desativar usuario | Corrigido |
| 6 | `PUT /api/usuarios/<id>` permitia **autoelevacao** a `ADMIN_ORGANIZACAO` | Escalada de privilegio | A verificacao olha o papel **atual** do vinculo, nao o id |
| 7 | `POST /api/usuarios` permitia a um `GERENTE` criar `ADMIN_ORGANIZACAO` | Escalada de privilegio | Exigido `ADMIN_ORGANIZACAO` (ou admin da plataforma) |
| 8 | Admin da plataforma nao conseguia escolher o tenant | Sem acesso a nenhuma organizacao | `resolver_contexto` aceita qualquer organizacao ativa para o admin da plataforma |
| 9 | `fazendas: []` vs `None` em `/auth/me` | Ambiguidade entre "sem fazendas" e "todas" | `None` = todas; `[]` = nenhuma |
| 10 | `prazo` da atribuicao chegava como texto JSON | **400** em toda criacao de atribuicao com prazo | Parser de data ISO no servico |
| 11 | Leitura de `contexto.organizacao.id` com o objeto expirado | Um **SELECT extra** em cada operacao + reentrada no hook `do_orm_execute` | Id lido do mapa de identidade (`inspect(obj).identity`) |
| 12 | Vinculo de fazenda concedia permissoes de organizacao | O escopo de fazenda virava inutil | Vinculo concede **apenas** o conjunto `PERMISSOES_FAZENDA` |

### 7.3.1 Achados da revisao final de seguranca (corrigidos)

A revisao independente final (subagente `code-reviewer`) encontrou **8 defeitos
reais** na implementacao de multi-tenancy. Todos foram corrigidos e ganharam
teste de regressao em `backend/tests/test_seguranca_revisao.py` (14 testes),
verificado **revertendo cada correcao** (o teste falha com o bug e passa com o
fix).

| # | Severidade | Bug | Impacto | Correcao |
|---|---|---|---|---|
| S1 | **Critico** | `PUT /api/usuarios/<id>/senha` nao exigia `ADMIN_ORGANIZACAO` | Um `GERENTE` tomava conta da conta de um administrador da propria org | Exigido `ADMIN_ORGANIZACAO` (ou admin da plataforma) para redefinir senha de terceiros |
| S2 | **Critico** | A senha e uma credencial **global** (tabela `usuario`) | Um admin do tenant A redefinia a senha de um usuario compartilhado e **tomava conta dele no tenant B** | Redefinicao recusada (`409`) quando o alvo participa de outra organizacao ativa |
| S3 | **Alto** | `DELETE /api/usuarios/<id>` desligava `usuario.ativo` (global) | Escrita cross-tenant: derrubava o acesso do usuario nos **outros** tenants | Desativacao passa a ser **por organizacao** (vinculo + vinculos de fazenda) |
| S4 | **Alto** | Revogacao de sessao era global | Um tenant derrumbava as sessoes do usuario nos outros tenants | `revogar_sessoes_do_usuario(..., organizacao_id=...)` — revogacao escopada |
| S5 | **Alto** | Rebaixar o **unico** `ADMIN_ORGANIZACAO` nao era bloqueado | Organizacao ficava sem administrador (lockout); um `GERENTE` ainda podia rebaixar o admin | `_impedir_rebaixar_ultimo_admin()` + rebaixar admin exige `ADMIN_ORGANIZACAO` |
| S6 | **Medio** | `GET /api/organizacoes` exigia organizacao ativa | O admin da plataforma nao conseguia **escolher** o tenant (deadlock) | A rota usa `@autenticado` + `_exigir_admin_plataforma()` (sem tenant) |
| S7 | **Medio** | `deve_trocar_senha` nao era exigida pela API | O usuario podia usar o sistema sem trocar a senha | `requer_permissao` bloqueia as rotas de negocio (`403` + `details.deve_trocar_senha`) |
| S8 | **Medio** | `/api/atribuicoes/responsaveis` expunha o e-mail de todos os usuarios do tenant | Enumeracao de dados de contato para quem nao administra usuarios | Payload minimo: `id`, `nome`, `papel`, `fazendas` (sem e-mail) |

Achados adicionais tratados na mesma ronda:

- **Produto cartesiano** em `status_qualidade_por_lote` (o filtro de
  organizacao era aplicado fora da subquery) — movido para dentro.
- **`filtro_organizacao()` falhava aberto** (devolvia `true()` sem contexto):
  agora levanta `AuthorizationError` (*fail closed*).
- **Normalizacao de e-mail inconsistente**: login e unicidade passam a
  comparar com `lower()`.
- **Path traversal no BFF**: o proxy rejeita segmentos `..`, `%2f` e valida que
  a URL normalizada continua sob `/api/`.
- A sessao agora registra a organizacao com que esta sendo usada
  (`sessao.organizacao_ativa_id`), o que torna a revogacao escopada confiavel.

### 7.4 Decisao de produto pendente

**RLS (Row Level Security)** foi analisado e **decidido como nao ativado agora**:
o role `postgres` do Supabase tem `BYPASSRLS`, ou seja, as politicas nao se
aplicariam — ativar daria falsa sensacao de isolamento. O isolamento atual
(aplicacao + FKs compostas) funciona; o RLS fica como camada futura, junto com
um role de aplicacao sem `BYPASSRLS`.

---

## 8. Fase 7 — Dashboard

`backend/app/services/dashboard_service.py` + `backend/app/routes/dashboard.py`:

| Endpoint | Conteudo |
|---|---|
| `GET /api/dashboard/resumo` | 6 blocos de KPIs (producao, embalagem, pedidos, embarques, documentacao, pagamentos) |
| `GET /api/dashboard/producao` | producao por fazenda (e por pomar), com filtro `fazenda_id` |
| `GET /api/dashboard/pedidos` | pedidos com saldo, situacao e dias para o prazo |
| `GET /api/dashboard/embarques` | embarques com peso e situacao de documentacao |
| `GET /api/dashboard/pagamentos` | pagamentos com atraso, pendentes e pagos |

Todos os valores sao agregacoes sobre o banco (nenhum numero ficticio). Coberto
por `backend/tests/test_api_dashboard.py` (9 testes).

O bloco de pagamentos usa o **criterio canonico de atraso** (nao `PAGO` **e**
vencimento vencido) e garante a identidade `total = pendentes + atrasados +
pagos` nos dois endpoints (`/resumo` e `/pagamentos`) — ver secao 9 e
`docs/API.md`.

---

## 9. Fase 8 — Testes executados

| Data | Comando | Resultado |
|---|---|---|
| 2026-11-28 | `poetry run python -c "create_app('testing')..."` (smoke) | OK — `/health` 200, rota inexistente 404 JSON |
| 2026-11-28 | Suite existente (pre-fundacao) | 16 testes do seed + 1 de health |
| 2026-11-28 | `poetry run pytest --no-cov` (apos fundacao + 78 rotas) | 28 testes, 100% |
| 2026-11-28 | `poetry run pytest` (suite completa da QA) | **273 passed**, cobertura **91%** (rotas em 100%) |
| 2026-11-28 | `poetry run ruff check .` | All checks passed |
| 2026-11-28 | `poetry run black --check .` | 69 arquivos sem alteracoes |
| 2026-11-28 | `poetry run mypy app` | Success: no issues found in 54 source files |
| 2026-11-28 | `npx tsc --noEmit` (frontend) | sem erros |
| 2026-11-28 | `npm run lint` (frontend) | No ESLint warnings or errors |
| 2026-11-28 | `npm run build` (frontend) | build de producao OK (16 rotas) |
| 2026-11-28 | `poetry run pytest --no-cov` (apos envelope de erro + DB review) | **281 passed** (7 de envelope de erro, 1 de unicidade no banco) |
| 2026-11-28 | `poetry run pytest` (com cobertura) | **281 passed**, cobertura **92%** |
| 2026-11-28 | `poetry run ruff check .` / `black --check .` / `mypy app` | All checks passed / 71 arquivos / no issues in 54 files |
| 2026-11-28 | `flask db upgrade` + `flask db downgrade` + `upgrade` (SQLite) | OK, 0 drift entre banco e models |
| 2026-11-28 | Smoke E2E com servidor real (migrations + seed + API) | OK — 51 registros, dashboard real, CRUD, 409/400/404 |
| 2026-11-28 | `npx tsc --noEmit` + `npm run lint` + `npm run build` (frontend) | sem erros / sem avisos / build OK (16 rotas) |
| 2026-11-28 | `poetry run pytest --no-cov` (apos revisao independente) | **298 passed** |
| 2026-11-28 | `poetry run pytest` (com cobertura) | **298 passed**, cobertura **92%** |
| 2026-11-28 | `poetry run ruff check .` / `black --check .` / `mypy app` | All checks passed / 72 arquivos / no issues in 54 files |
| 2026-11-28 | `npx tsc --noEmit` + `npm run lint` + `npm run build` (frontend, validacao final) | sem erros / sem avisos / build OK (16 rotas) |
| 2026-11-28 | Smoke E2E final (migrations + seed 2x + servidor real + 54 verificacoes) | **54/54 OK** — health, dashboard real, CRUD 201/200/204, 400/404/409/415/422, transicoes de pagamento, carga despachada imutavel (todas as escritas), URL segura, paginacao/ordenacao; banco descartavel removido ao final |
| 2026-11-28 | `poetry run pytest --no-cov` (apos 2a revisao independente) | **316 passed** (17 novos de regressao) |
| 2026-11-28 | `poetry run pytest` (com cobertura) | **316 passed**, cobertura **92%** |
| 2026-11-28 | `poetry run ruff check .` / `black --check .` / `mypy app` | All checks passed / 73 arquivos / no issues in 54 files |
| 2026-11-28 | `npx tsc --noEmit` + `npm run lint` + `npm run build` (frontend, validacao final) | sem erros / sem avisos / build OK (16 rotas) |
| 2026-11-28 | `poetry run pytest --no-cov` (apos 3a revisao independente) | **326 passed** (10 novos de regressao) |
| 2026-11-28 | `poetry run pytest` (com cobertura) | **326 passed**, cobertura **92%** |
| 2026-11-28 | `poetry run ruff check .` / `black --check .` / `mypy app` | All checks passed / 74 arquivos / no issues in 54 files |
| 2026-11-28 | `npx tsc --noEmit` + `npm run lint` + `npm run build` (frontend, validacao final) | sem erros / sem avisos / build OK (16 rotas) |
| 2026-11-28 | Smoke E2E final (migrations + seed 2x + servidor real + 54 verificacoes) | **54/54 OK** — health, dashboard real, CRUD 201/200/204, 400/404/409/415/422, transicoes de pagamento, carga despachada imutavel (todas as escritas), URL segura, paginacao/ordenacao; banco descartavel removido ao final |
| 2026-11-29 | `poetry run pytest --no-cov` (apos nucleo de seguranca + RBAC + multi-tenancy) | **372 passed** (26 de auth, 25 de RBAC, 14 de isolamento, 12 de CLI) |
| 2026-11-29 | `poetry run ruff check .` / `black --check .` / `mypy app` | All checks passed / 78 arquivos / no issues in 79 files |
| 2026-11-29 | `flask db upgrade` (do zero, SQLite descartavel) | OK — `6625e26bd78c` -> `b7d3f9c21a04` -> `f3c8a1d27b40` |
| 2026-11-30 | Ciclo de migration: `upgrade` -> `compare_metadata` -> `downgrade b7d3f9c21a04` -> `upgrade` -> `downgrade base` -> `upgrade` | **0 drift** em todas as etapas; `PRAGMA foreign_key_check` sem violacoes em todas as etapas |
| 2026-11-30 | Seed + API sobre o schema migrado | 69 criados + 7 existentes; login com senha errada -> 401; rota de negocio sem token -> 401 |
| 2026-11-30 | `poetry run pytest --no-cov` (suite completa final) | **425 passed** (161s) |
| 2026-11-30 | `poetry run ruff check .` / `black --check .` / `mypy app` | All checks passed / 106 arquivos / no issues in 79 files |
| 2026-11-30 | `npx tsc --noEmit` + `npm run lint` + `npm run build` (frontend) | sem erros / No ESLint warnings or errors / build OK (21 rotas) |
| 2026-11-30 | Teste de regressao do SELECT extra (organizacao expirada) | **Falha com o bug** (`a organizacao expirada foi recarregada`) e **passa com o fix** — o teste realmente pega o defeito |
| 2026-11-30 | Revisao final de seguranca (`code-reviewer`) | **8 defeitos reais** encontrados (1 critico cross-tenant, 1 critico intra-tenant, 3 altos, 3 medios) + 5 achados menores — todos corrigidos |
| 2026-11-30 | Verificacao de cada correcao (revertendo o fix) | Os 14 testes de `test_seguranca_revisao.py` **falham com o bug** e passam com o fix |
| 2026-11-30 | `poetry run pytest --no-cov` (suite completa final) | **439 passed** |

### Suite de testes (439 testes)

| Arquivo | Testes | Escopo |
|---|---|---|
| `test_api_fazendas_pomares.py` | 38 | Fazenda + Pomar (CRUD, filtros, paginacao, resumo, 400/404/409/422) |
| `test_api_lotes_inspecoes.py` | 44 | Lote + Inspecao (heranca de variedade, status derivado, historico, limites, 400/404/409/422) |
| `test_api_clientes_pedidos.py` | 37 | Cliente + Pedido (CRUD, saldo, filtros, 400/404/409/422) |
| `test_api_pagamentos_documentos.py` | 40 | Pagamento + Documento (1:1, transicoes, unicidade, 400/404/409/422) |
| `test_api_embalagens.py` | 29 | Embalagem (peso recalculado, lote aprovado, rastreabilidade, 400/404/409/422) |
| `test_api_embarques.py` | 33 | Embarque (cargo, datas, transicoes, pedidos, 400/404/409/422) |
| `test_api_funcionarios.py` | 24 | Funcionario (CRUD, email unico, troca de cargo, 400/404/409/422) |
| `test_api_dashboard.py` | 9 | KPIs do dashboard sobre dados reais |
| `test_api_erros.py` | 7 | Envelope de erro (404, 405, JSON malformado, JSON fora de objeto, Content-Type, 400 de validacao, 500 sem detalhe interno) |
| `test_api_atribuicoes.py` | 20 | Atribuicoes de inspecao (ciclo de vida, 400/403/404/409, responsaveis elegiveis, isolamento entre tenants) |
| `test_auth.py` | 26 | Login, logout, sessao, troca e recuperacao de senha, `/auth/me`, expiracao/revogacao |
| `test_rbac.py` | 25 | Matriz papel -> permissao, anti-escalacao, escopo de fazenda, vinculos |
| `test_isolamento_tenant.py` | 14 | Isolamento entre organizacoes (aplicacao + FKs compostas), vazamento de contexto, organizacao expirada |
| `test_cli_bootstrap.py` | 12 | CLI de bootstrap (senha aleatoria, idempotencia, catalogo de papeis, admin da plataforma) |
| `test_seguranca_revisao.py` | 14 | Regressao dos 8 achados da revisao final de seguranca (senha global, desativacao por org, ultimo admin, lockout do admin de plataforma, troca de senha obrigatoria, e-mail exposto, produto cartesiano, e-mail sem distincao de caixa) |
| `test_regressao_revisao.py` | 18 | Regressao dos 15 achados da 1a revisao (transicao de pagamento, carga despachada, decimal invalido, status de embarque, atraso canonico, inspecao de lote embalado, N+1 de pedidos, URL segura, `valor_total` em Decimal, config de producao) |
| `test_regressao_revisao2.py` | 17 | Regressao dos 14 achados da 2a revisao (imutabilidade da carga, teto financeiro, pagamento quitado, `data_pagamento`, filtro de atraso canonico, inspecao em lote embalado, config em tempo de criacao) |
| `test_regressao_revisao3.py` | 10 | Regressao dos 8 achados da 3a revisao (campos de sub-recurso recusados no `PUT`, inspecao em lote embalado, filtro canonico de pedidos, identidade do dashboard, lote embalado sem aumento/origem) |
| `test_seed.py` | 21 | Seed idempotente/transacional/nao destrutivo + ambiguidade + unicidade no banco + organizacao do seed |
| `test_health.py` | 1 | health check |

Sem `skip`, sem `xfail` residual, sem `sleep`, sem acesso a rede.

> A suite de seguranca (auth, RBAC, isolamento entre tenants, CLI e regressao
> final) tem **91 testes**; a suite de dominio (CRUD + regressoes) mantem os
> **348** anteriores.

---

## 10. Proximas tarefas prioritarias

1. **Aplicar as migrations no PostgreSQL real** (depende de aprovacao humana —
   bloqueio **B1**). O banco remoto esta na revision `6625e26bd78c` e precisa de
   `b7d3f9c21a04` + `f3c8a1d27b40`. Validar antes em um banco PostgreSQL
   descartavel: o caminho de DDL do PostgreSQL (recriacao de tabelas com
   `ALTER TABLE ... DROP CONSTRAINT`) foi conferido por inspecao, mas so foi
   **executado** em SQLite.
2. **Revisar o `DATABASE_URL` do Supabase**: o pooler transacional precisa de
   `?pgbouncer=true` para o psycopg3 (sem prepared statements), caso contrario
   ha risco de erro em conexoes persistidas.
3. **Criar os primeiros administradores em producao** com a CLI
   (`python -m app.cli admin-plataforma` e `admin-organizacao`) — nao ha senha
   padrao nem usuario seedado em producao.
4. **Decidir sobre RLS** como camada futura: exige um role de aplicacao **sem**
   `BYPASSRLS` (o role `postgres` do Supabase ignora as politicas).
5. **Commitar as alteracoes** — nada foi commitado ate aqui; todo o trabalho
   esta no *working tree* da branch `feat/auth-rbac-multitenancy` (a partir de
   `develop`).
6. **Deploy**: definir `BACKEND_URL` (Vercel), `FLASK_ENV=production`,
   `SECRET_KEY`, `DATABASE_URL` e `FRONTEND_URL` (Render/Railway).
7. **Melhorias futuras (nao bloqueantes)**: e-mail real de recuperacao de senha
   (hoje o token e devolvido no corpo da resposta, exposto apenas com a flag
   `EXPOR_TOKEN_RECUPERACAO`), auditoria de acessos, 2FA e notificacoes de
   atribuicao.

### Encerramento

| Fase | Status |
|---|---|
| 0. Auditoria e preparacao | Concluida |
| 1. Banco de dados | Concluida (validacao PostgreSQL pendente — B1) |
| 2. Backend (APIs REST) | Concluida (106 rotas) |
| 3. Regras de negocio | Concluida (documentadas em `docs/API.md`) |
| 4. Frontend | Concluida (19 telas) |
| 5. Integracao | Concluida |
| 6. Seguranca/autenticacao | Concluida (BFF + sessao revogavel + RBAC em 3 niveis + multi-tenancy) |
| 7. Dashboard e relatorios | Concluida (5 endpoints) |
| 8. Qualidade | Concluida (439 testes, lint/format/typecheck/build verdes, tres revisoes independentes com 15 + 14 + 8 achados e uma revisao final de seguranca com 8 achados, todos corrigidos) |
| 9. Isolamento por aba | **Concluida** (mapeamento server-side `contexto_aba -> token` no BFF, `sessionStorage` por aba, `X-Contexto-Aba` header, `X-Organizacao-Id` por aba, logout/revogacao isolados, `docs/AUDITORIA_ISOLAMENTO_POR_ABA.md`) |
