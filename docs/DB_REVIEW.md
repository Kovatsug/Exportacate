# Revisão de banco de dados — Exportacate

Revisão do schema (11 entidades de domínio + 8 entidades de identidade/tenancy
+ 2 tabelas de associação), das regras de integridade e das migrations do
backend. Data: 2026-11-29.

- Escopo: `backend/app/models/**`, `backend/migrations/**`.
- Validação: SQLite local (upgrade → downgrade → upgrade), `compare_metadata`
  contra os models e smoke test com seed + API real.
- Não validado: PostgreSQL real (ver [Bloqueio B1](#5-bloqueio-b1-postgresql)).

---

## 1. Resumo executivo

O schema original (migration `6625e26bd78c`) era **funcional, porém permissivo**:
os enums eram gravados como `VARCHAR` sem restrição de domínio, quantidades e
valores não tinham mínimo garantido, uma mesma variedade de pomar podia ser
cadastrada várias vezes na mesma fazenda e as duas tabelas de associação
usavam `ON DELETE CASCADE` (apagavam histórico de rastreabilidade em silêncio).

A revision `b7d3f9c21a04` fecha essas lacunas **de forma aditiva**: nenhuma
migration aplicada foi alterada ou removida, e todo `downgrade` volta
exatamente ao estado anterior.

A revision `f3c8a1d27b40` acrescenta o **multi-tenancy com RBAC**: a coluna
`organizacao_id` em todas as tabelas de negócio, chaves estrangeiras
**compostas** que recusam vínculos entre organizações, e as tabelas de
identidade (`organizacao`, `papel`, `usuario`, `usuario_organizacao`,
`usuario_fazenda`, `usuario_plataforma`, `sessao`) e a entidade
`inspecao_atribuicao`.

| Dimensão | Antes | Depois |
|---|---|---|
| CHECK constraints | 0 | 15 |
| UNIQUE de chave natural | parcial (nome de fazenda, e-mail) | + `pomar (fazenda_id, variedade)` + unicidade por tenant |
| FKs em tabelas de associação | `CASCADE` (perde histórico) | `RESTRICT` (bloqueia exclusão) |
| Índices de apoio | 26 | 30 (+ índices por tenant) |
| Tabelas de negócio com tenant | 0 | 13 (todas com `organizacao_id`) |
| FKs compostas `(id, organizacao_id)` | 0 | 1 por relacionamento pai→filho |
| Drift schema × models | 0 | 0 |

---

## 2. Achados e decisões

### 2.1 Enums sem restrição de domínio — **ALTO** (corrigido)

`sa.Enum(..., native_enum=False)` grava as colunas de enumeração como
`VARCHAR` **sem** `CHECK`. A API validava o valor na entrada, mas qualquer
escrita fora da API (script, `psql`, job futuro) gravaria lixo silencioso.

**Decisão:** `CHECK` explícito em todas as 6 colunas de enumeração
(`funcionario.cargo`, `inspecao_qualidade.resultado`, `embalagem.tipo`,
`embarque.status`, `documento_exportacao.tipo`, `pagamento.status`), com o
domínio fechado listados em `docs/API.md`.

### 2.2 Quantidades e valores sem mínimo — **ALTO** (corrigido)

A API já recusava `quantidade_kg <= 0`, `area_hectares <= 0`,
`percentual_defeitos` fora de `[0, 100]`, `valor <= 0` e
`quantidade_atendida_kg <= 0`, mas o banco aceitaria qualquer valor.

**Decisão:** CHECKs espelhando exatamente as regras da API:

| Constraint | Tabela | Regra |
|---|---|---|
| `ck_pomar_area_hectares_positivo` | `pomar` | `area_hectares > 0` |
| `ck_lote_colheita_quantidade_kg_positivo` | `lote_colheita` | `quantidade_kg > 0` |
| `ck_lote_embalagem_quantidade_kg_positivo` | `lote_embalagem` | `quantidade_kg > 0` |
| `ck_embarque_pedido_quantidade_atendida_kg_positivo` | `embarque_pedido` | `quantidade_atendida_kg > 0` |
| `ck_pedido_quantidade_solicitada_kg_positivo` | `pedido` | `quantidade_solicitada_kg > 0` |
| `ck_pedido_preco_acordado_por_kg_positivo` | `pedido` | `preco_acordado_por_kg > 0` |
| `ck_pagamento_valor_positivo` | `pagamento` | `valor > 0` |
| `ck_inspecao_qualidade_percentual_defeitos_faixa` | `inspecao_qualidade` | `0 <= percentual_defeitos <= 100` |
| `ck_embalagem_peso_total_kg_nao_negativo` | `embalagem` | `peso_total_kg >= 0` |

> `embalagem.peso_total_kg` usa `>= 0` (e não `> 0`) porque a embalagem nasce
> com `0.00` quando ainda não há lotes vinculados — o peso é recalculado pela
> API. Tornar o CHECK `> 0` quebraria a criação de embalagens.

### 2.3 Pomar duplicado na mesma fazenda — **MÉDIO** (corrigido)

`pomar_service` já tratava `(fazenda_id, variedade)` como chave natural e
devolvia `409 CONFLICT`, mas o banco permitia a duplicata (o seed ainda
precisava detectar a ambiguidade em vez de poder impedi-la).

**Decisão:** `UNIQUE (fazenda_id, variedade)` → `uq_pomar_fazenda_variedad`.
A unicidade passa a ser garantida pelas duas camadas (serviço e banco).

> Impacto no seed: o seed deixou de poder encontrar pomares ambíguos e passa a
> receber `IntegrityError` do banco nesse caso. O teste
> `test_seed_rejeita_chave_natural_ambigua` foi reescrito para exercitar a
> detecção de ambiguidade em `lote_colheita` (chave que o banco permite
> duplicar), mantendo a cobertura do ramo de ambiguidade do seed.

### 2.4 FKs `CASCADE` apagando histórico — **ALTO** (corrigido)

`lote_embalagem` e `embarque_pedido` usavam `ON DELETE CASCADE`: apagar um
lote, uma embalagem, um embarque ou um pedido removia silenciosamente os
vínculos de rastreabilidade (qual kg de qual lote foi em qual embarque).

**Decisão:** `ON DELETE RESTRICT` + nomes explícitos
(`fk_lote_embalagem_lote_id`, `fk_lote_embalagem_embalagem_id`,
`fk_embarque_pedido_embarque_id`, `fk_embarque_pedido_pedido_id`). As demais
FKs do schema já usavam `RESTRICT`.

O comportamento da API não muda: o serviço bloqueia a exclusão com
`409 CONFLICT` antes de chegar ao banco; o `RESTRICT` é a rede de segurança
para escrita fora da API.

### 2.5 Índices ausentes para consultas do dashboard e das listagens — **BAIXO** (corrigido)

Consultas por `variedade` (lotes e pomares) e pela FK inversa das tabelas de
associação não tinham índice próprio (a FK inversa de uma PK composta não é
indexada automaticamente).

**Decisão:** `ix_pomar_variedad`, `ix_lote_colheita_variedad`,
`ix_lote_embalagem_embalagem_id`, `ix_embarque_pedido_pedido_id`.

Os demais índices dos modelos (`ix_cliente_pais_nome`, `ix_funcionario_cargo_nome`,
`ix_embarque_status_data`, `ix_embarque_responsavel_data`,
`ix_documento_embarque_tipo`, `ix_documento_numero_tipo`,
`ix_embalagem_embarque_tipo`, `ix_inspecao_lote_data`,
`ix_inspecao_resultado_data`, `ix_pagamento_status_vencimento`,
`ix_pagamento_pedido`, `ix_pedido_cliente_prazo`) já existiam na migration
inicial e foram preservados.

### 2.6 Nomes de constraint ausentes nas FKs — **BAIXO** (corrigido)

As FKs das tabelas de associação eram criadas sem nome, o que impede
`ALTER TABLE ... DROP CONSTRAINT` em migrações futuras (e impede o downgrade
limpo da revision de integridade).

**Decisão:** todas as FKs das tabelas de associação receberam nome explícito.

### 2.7 `Numeric` anotado como `float` — **MÉDIO** (corrigido)

Os campos `Numeric` (`quantidade_kg`, `area_hectares`, `valor`,
`preco_acordado_por_kg`, `peso_total_kg`, `percentual_defeitos`) estavam
anotados como `Mapped[float]`, o que escondia a imprecisão de `float` (0.1 +
0.2) em valores monetários e de peso.

**Decisão:** `Mapped[Decimal]`, coerente com `backend/app/services/quantidades.py`,
que faz as agregações em `Decimal`.

### 2.8 Enums como `str, Enum` — **BAIXO** (corrigido)

`class X(str, enum.Enum)` faz `str(X.INSPECTOR)` devolver
`"CargoFuncionario.INSPECTOR"` (o nome da classe, não o valor), o que quebra
logs e mensagens formatadas.

**Decisão:** `enum.StrEnum` (Python 3.11+), em que `str()` devolve o valor.
O contrato JSON não muda: os serializers usam `.value` explicitamente.

### 2.9 Itens **não** alterados (decisão consciente)

- **Sem `ON DELETE CASCADE` em tabelas de entidade.** Todas as FKs de entidade
  já usam `RESTRICT`, coerente com as regras de exclusão da API.
- **Sem índice único em `cliente_importador.nome`.** A unicidade do nome de
  cliente é garantida pela API (`409 CONFLICT`); nomes repetidos são
  aceitos no banco para permitir homônimos legítimos (empresas diferentes com
  o mesmo nome comercial em países diferentes).
- **Sem trigger de auditoria.** `created_at`/`updated_at` são mantidos pela
  aplicação (`TimestampMixin`); triggers adicionariam complexidade sem
  ganho no escopo atual.
- **Sem índice de busca full-text.** A busca textual (`q`) usa `LIKE`; volumes do
  projeto não justificam FTS ainda.

---

## 3. Revisão multi-tenant e RBAC — `f3c8a1d27b40`

### 3.1 Tenant desnormalizado em todas as tabelas de negócio

**Achado:** sem uma marca do tenant, qualquer consulta que esquecesse o filtro
vazaria dados entre clientes — e o banco não teria como recusar a ligação.

**Decisão:** todas as 13 tabelas de negócio (11 entidades + `lote_embalagem` +
`embarque_pedido`) têm a coluna `organizacao_id` (`NOT NULL`, FK para
`organizacao`, indexada). A desnormalização é deliberada: ela permite filtrar
por tenant em qualquer consulta sem junção e mantém o filtro aplicável às
agregações em nível *Core* (que não passam pelo ORM).

### 3.2 Chaves estrangeiras compostas

**Achado:** com FKs simples (`pai_id -> pai.id`), o banco aceitaria, por
exemplo, um `lote_colheita` da organização A apontando para um `pomar` da
organização B. A aplicação recusaria, mas o banco não.

**Decisão:** todo relacionamento pai→filho dentro do mesmo tenant usa
`(pai_id, organizacao_id) -> pai(id, organizacao_id)`, com o par
`(id, organizacao_id)` declarado `UNIQUE` no pai (necessário para a FK
composta). Nomes no padrão `fk_<tabela>_<pai>_organizacao`.

Exemplo:

| Tabela | Constraint | Colunas |
|---|---|---|
| `lote_colheita` | `fk_lote_colheita_pomar_organizacao` | `(pomar_id, organizacao_id)` → `pomar(id, organizacao_id)` |
| `inspecao_qualidade` | `fk_inspecao_qualidade_lote_organizacao` | `(lote_id, organizacao_id)` → `lote_colheita(id, organizacao_id)` |
| `usuario_fazenda` | `fk_usuario_fazenda_fazenda_organizacao` | `(fazenda_id, organizacao_id)` → `fazenda(id, organizacao_id)` |

Com isso, o vínculo entre organizações diferentes é **recusado pelo próprio
banco** (`IntegrityError`), e não apenas pela aplicação.

### 3.3 Tabelas de identidade e tenancy

| Tabela | Papel | Observações |
|---|---|---|
| `organizacao` | Raiz do tenant | `slug` único global; `ativo` |
| `papel` | Catálogo de papéis | Código único; `nivel` (1/2/3) e `escopo` (`PLATAFORMA`/`ORGANIZACAO`/`FAZENDA`) |
| `usuario` | Conta de login | E-mail único **global**; hash `scrypt`; `ativo`; `deve_trocar_senha` |
| `usuario_organizacao` | Vínculo de nível organização | `UNIQUE (usuario_id, organizacao_id)` |
| `usuario_fazenda` | Vínculo de nível fazenda | `UNIQUE (usuario_id, fazenda_id)`; FK composta com a fazenda |
| `usuario_plataforma` | Vínculo de nível plataforma | `usuario_id` **único** — um usuário, no máximo, um vínculo global |
| `sessao` | Sessões revogáveis | Guarda apenas o **hash SHA-256** do token; `expira_em`, `revogada_em` |
| `inspecao_atribuicao` | Tarefa de inspeção | `responsavel_id`, `atribuida_por_id`, `status`, `prazo`, `inspecao_id` |

Decisões de modelagem relevantes:

- **E-mail único global** (e não por organização): a mesma pessoa pode
  participar de várias organizações, e a conta de login é única.
- **`usuario_plataforma` separado** de `usuario_organizacao`: é o que impede
  que um administrador de empresa se autoeleve a administrador global. A
  tabela é preenchida **apenas** pela CLI.
- **O token de sessão nunca é gravado em claro**: a tabela guarda o hash
  SHA-256; a revogação é imediata (`revogada_em`).
- **`papel` é catálogo, não configuração**: a matriz papel → permissões vive em
  código (`app/auth/permissions.py`), versionada e testável. A tabela permite
  desativar um papel sem apagar o histórico de vínculos.

### 3.4 Backfill dos dados legados

**Decisão:** a migration cria uma organização única (`00000000-0000-4000-8000-000000000001`,
slug `organizacao-legado`) que recebe **todos** os dados existentes, e semeia
o catálogo de papéis do RBAC com ids determinísticos. Nenhum dado é apagado e
nenhuma escrita fica sem tenant.

### 3.5 Estratégia de recriação das tabelas

O SQLite não suporta `ALTER TABLE ... ADD CONSTRAINT` nem remover FKs; o
PostgreSQL, por outro lado, não aceita `DROP TABLE` enquanto outra tabela
apontar para ela. Por isso a migration usa a estratégia portátil de
**recriar a tabela**: `CREATE TABLE <tabela>_novo` → `INSERT ... SELECT` →
`DROP TABLE <tabela>` → `RENAME`. As constraints e os índices são escritos
manualmente (nada de `reflect`), e no PostgreSQL as FKs simples do schema
legado são removidas antes de qualquer `DROP TABLE`.

No SQLite, a migration desliga `PRAGMA foreign_keys` durante a recriação e o
liga no fim — sem isso, o `DROP TABLE` falharia por causa das FKs legadas.

### 3.6 RLS (Row Level Security) — **decidido: não ativar agora**

**Análise:** o *role* `postgres` do Supabase tem `BYPASSRLS`, ou seja, as
políticas de RLS **não se aplicam** a conexões feitas com ele. Ativar RLS sem
trocar o role de conexão produziria a falsa sensação de isolamento — as
políticas existiriam, mas não seriam aplicadas.

**Decisão:** o isolamento é garantido por duas camadas que funcionam hoje
(aplicação + FKs compostas). O RLS fica como **camada futura** (defesa em
profundidade), a ser ativada junto com um role de aplicação sem `BYPASSRLS` e
as políticas correspondentes por tabela.

### 3.7 Checklist da revision

- [x] Aditiva: nenhuma migration aplicada foi alterada.
- [x] `upgrade` → `downgrade` → `upgrade` executado com sucesso em SQLite **e em PostgreSQL 16**.
- [x] `PRAGMA foreign_key_check` sem violações após o upgrade (SQLite).
- [x] `compare_metadata` retorna **0 diferenças** entre banco migrado e models (SQLite **e** PostgreSQL).
- [x] Dados legados preservados (backfill para a organização "legado").
- [x] FKs compostas recusam vínculo entre organizações (teste automatizado).
- [x] Seed executa sobre o schema migrado e é idempotente.
- [x] `downgrade` remove exatamente o que o `upgrade` adicionou.
- [x] Suíte de concorrência (18 testes) passa em PostgreSQL real, com `SELECT ... FOR UPDATE`.

### 3.8 Riscos conhecidos

| Risco | Mitigação |
|---|---|
| SQLite em produção | Não suportado (ver `config.py`); PostgreSQL é o alvo. |
| Volume da recriação | 13 tabelas recriadas dentro de uma única transação; em PostgreSQL, a troca acontece dentro de uma transação. |
| `DROP TABLE` com dependências | As FKs simples legadas são removidas antes, e as FKs compostas só são criadas após a recriação dos pais. |

### 3.9 `PRIMARY KEY` × `UNIQUE` redundante nas tabelas associativas — **corrigido**

**Achado (auditoria de concorrência e isolamento):** os models declaravam, em
`lote_embalagem` e `embarque_pedido`, uma `UNIQUE` sobre as **mesmas** colunas
da chave primária composta (`(lote_id, embalagem_id)` e
`(embarque_id, pedido_id)`).

Isso é redundante — a PK composta já **garante** a unicidade — e produzia dois
efeitos observados empiricamente:

1. **Drift models × schema no PostgreSQL.** Em PostgreSQL, `CREATE TABLE` com
   `PRIMARY KEY (a, b)` **e** `UNIQUE (a, b)` sobre as mesmas colunas materializa
   **um único** índice/constraint (o `UNIQUE` absorve a PK, ou a PK absorve o
   `UNIQUE`, conforme a ordem de declaração). O schema final ficava com **uma**
   constraint, enquanto os models declaravam **duas** → `compare_metadata`
   reportava `add_constraint` para as duas tabelas. No SQLite as duas
   constraints coexistem (o drift era 0), o que mascarava a divergência.
2. **Conflito de nome de índice.** O nome de uma constraint `UNIQUE` é, no
   PostgreSQL, um nome de **índice**, único por *schema*. Recriar a tabela com
   `uq_lote_embalagem` enquanto a tabela antiga ainda existia falhava com
   `DuplicateTable: relation "uq_lote_embalagem" already exists`.

**Correção:** a `UNIQUE` redundante foi removida dos models
(`backend/app/models/associations.py`) e da spec final da revision
`f3c8a1d27b40` (que recria as duas tabelas). A unicidade continua **garantida
pela PK composta** — nenhuma regra de integridade foi afrouxada. As specs
*legadas* (usadas pelo `downgrade`) foram mantidas intactas, para que o
`downgrade` restaure exatamente o schema da revision `b7d3f9c21a04`.

**Resultado:** `compare_metadata` retorna **0 divergências** em PostgreSQL **e**
em SQLite; o ciclo `upgrade` → `downgrade` → `upgrade` foi executado nos dois
motores sem erro.

> Nota: `ALTER TABLE ... ADD CONSTRAINT uq_x UNIQUE (a, b)` **criaria** as duas
> constraints no PostgreSQL (o problema é específico do `CREATE TABLE`), mas
> manter uma constraint duplicada em produção não agrega integridade — só
> custo de escrita. Optou-se pela remoção da redundância.

---

## 4. A migration `b7d3f9c21a04`

### 3.1 Por que reconstrução manual nas tabelas de associação

O SQLite não suporta `ALTER TABLE ... ADD/DROP CONSTRAINT` e as FKs originais
foram criadas **sem nome**, o que impede removê-las via `DROP CONSTRAINT`.
Opções descartadas:

1. `batch_alter_table` com `drop_constraint` — exige constraint nomeada, e a
   migration inicial não nomeou as FKs.
2. Alterar a migration inicial — proibido (migration aplicada é imutável).

Adotado: **recriar a tabela** (`CREATE TABLE ..._novo` → `INSERT ... SELECT` →
`DROP` → `RENAME`), preservando os dados e funcionando de forma idêntica em
SQLite e PostgreSQL. As tabelas de entidade usam `batch_alter_table`, que o
Alembic reconstrói automaticamente no SQLite e traduz para `ALTER TABLE` no
PostgreSQL.

### 3.2 Checklist da revision

- [x] Aditiva: nenhuma migration aplicada foi alterada.
- [x] `upgrade` → `downgrade` → `upgrade` executado com sucesso em SQLite.
- [x] `compare_metadata` retorna **0 diferenças** entre banco migrado e models.
- [x] Dados preservados na reconstrução das tabelas de associação.
- [x] Seed executa sobre o schema migrado (51 registros) e é idempotente.
- [x] CHECKs testados com `INSERT` inválido → `IntegrityError` em todos os casos.
- [x] `downgrade` remove exatamente o que o `upgrade` adicionou.

### 3.3 Riscos conhecidos

| Risco | Mitigação |
|---|---|
| SQLite em produção | Não suportado (ver `config.py`); PostgreSQL é o alvo. |
| Dados já inválidos no banco | O `ALTER TABLE ... ADD CONSTRAINT` falha se houver linhas que violem a regra. Em produção, rodar o `CHECK` equivalente em `SELECT` antes de aplicar a migration. |
| Reconstrução de tabela associativa | Preserva dados via `INSERT ... SELECT`; em PostgreSQL, a troca acontece dentro de uma transação. |

---

## 5. PostgreSQL — bloqueio B1 **resolvido**

O ambiente local original **não possuía** Docker, `psql` nem servidor
PostgreSQL, e o PostgreSQL remoto (Supabase, em `backend/.env`) **não foi
tocado** — nem para leitura destrutiva, nem para aplicar migrations.

A auditoria de concorrência e isolamento-multiusuário instalou um **PostgreSQL
16.10 portátil e descartável** (diretório temporário, porta `127.0.0.1:55432`,
autenticação `trust`, banco efêmero) **exclusivamente para validação**. Nenhum
banco remoto, de homologação ou de produção foi acessado ou alterado.

Com ele, o caminho de DDL do PostgreSQL foi **de fato executado** (não apenas
conferido por inspeção):

| Verificação | Resultado |
|---|---|
| `upgrade` do zero (`6625e26bd78c` → `b7d3f9c21a04` → `f3c8a1d27b40` → `c4d5e6f7a8b9`) | **OK** |
| `compare_metadata` (schema migrado × models) | **0 divergências** |
| `downgrade b7d3f9c21a04` → `upgrade` | **OK**, 0 divergências |
| `PRAGMA foreign_key_check` (SQLite) | sem violações |
| `INSERT` com `fazenda_id` de outra organização | **recusado** pelo banco (`FOREIGN KEY constraint failed`) |
| Suíte de concorrência (18 testes, threads reais) | **18 passed** |
| `SELECT ... FOR UPDATE` + escrita concorrente | comportamento de produção reproduzido |

Achados específicos do PostgreSQL que só apareceram na execução real (e que
foram corrigidos):

1. `DuplicateTable: relation "uq_lote_embalagem" already exists` — nomes de
   índice de constraint `UNIQUE` são únicos por *schema*; a constraint é
   liberada antes de recriar a tabela (ver `f3c8a1d27b40` e `b7d3f9c21a04`).
2. A PK renomeada pelo `RENAME TABLE` conservava o nome da tabela temporária
   (`<tabela>_novo_pkey`) — é renomeada explicitamente para `<tabela>_pkey`.
3. `FOR UPDATE cannot be applied to the nullable side of an outer join` — o
   `SELECT ... FOR UPDATE` passou a usar `of=<model>`, restringindo o lock à
   tabela alvo (`app/auth/escopo.py`).

**Pendência que permanece:** a aplicação da migration no PostgreSQL **remoto**
do Supabase continua sendo uma ação humana (o banco remoto está em
`6625e26bd78c` e precisa de `b7d3f9c21a04` + `f3c8a1d27b40` +
`c4d5e6f7a8b9`). A validação local prova que o DDL funciona, mas não
substitui o *staging* com dados reais.

---

## 6. Referências

- Models: `backend/app/models/**` (fonte da verdade do `create_all()`).
- Migrations: `backend/migrations/versions/`.
- Contrato da API: `docs/API.md`.
- Progresso: `docs/DEVELOPMENT_PROGRESS.md`.
