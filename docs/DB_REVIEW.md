# Revisão de banco de dados — Exportacate

Revisão do schema (11 entidades + 2 tabelas de associação), das regras de
integridade e das migrations do backend. Data: 2026-11-28.

- Escopo: `backend/app/models/**`, `backend/migrations/**`.
- Validação: SQLite local (upgrade → downgrade → upgrade), `compare_metadata`
  contra os models e smoke test com seed + API real.
- Não validado: PostgreSQL real (ver [Bloqueio B1](#bloqueio-b1-postgresql)).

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

| Dimensão | Antes | Depois |
|---|---|---|
| CHECK constraints | 0 | 15 |
| UNIQUE de chave natural | parcial (nome de fazenda, e-mail) | + `pomar (fazenda_id, variedade)` |
| FKs em tabelas de associação | `CASCADE` (perde histórico) | `RESTRICT` (bloqueia exclusão) |
| Índices de apoio | 26 | 30 |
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

## 3. A migration `b7d3f9c21a04`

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

## 4. Bloqueio B1: PostgreSQL

O ambiente local **não possui** Docker, `psql` nem servidor PostgreSQL, e o
PostgreSQL remoto (Supabase, em `backend/.env`) **não foi tocado** — nem
para leitura destrutiva, nem para aplicar migrations.

Consequência: a revision foi validada apenas em SQLite. Em PostgreSQL, o
comportamento esperado é:

- `batch_alter_table` emite `ALTER TABLE ... ADD CONSTRAINT` (sem reconstrução).
- `CREATE TABLE ..._novo` + `INSERT ... SELECT` + `DROP` + `RENAME` funciona
  igual, com a FK `RESTRICT` já nomeada.
- Os `CHECK` com literais (`resultado IN ('APROVADO', 'REPROVADO')`) são
  válidos: o PostgreSQL converte o literal desconhecido para o tipo da coluna.

**Pendência:** validar `flask db upgrade` em um PostgreSQL descartável antes
de promotes a migration para produção. Requer aprovação humana para usar o
Supabase remoto ou uma instância local via Docker.

---

## 5. Referências

- Models: `backend/app/models/**` (fonte da verdade do `create_all()`).
- Migrations: `backend/migrations/versions/`.
- Contrato da API: `docs/API.md`.
- Progresso: `docs/DEVELOPMENT_PROGRESS.md`.
