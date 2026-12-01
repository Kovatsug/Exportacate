# API REST — Exportacate

Contrato canonico da API do backend (`backend/`). O frontend **deve** consumir
exatamente este contrato.

- **Base URL**: `http://localhost:5000/api` (producao: `BACKEND_URL` + `/api`)
- **Formato**: JSON (UTF-8)
- **Autenticacao**: `Authorization: Bearer <token>` (o token vem do login e e
  guardado em cookie `HttpOnly` pelo BFF do frontend).
- **Organizacao ativa**: header `X-Organizacao-Id: <uuid>` (obrigatorio para
  as rotas de negocio; o administrador da plataforma escolhe o tenant por ele).
- **Health check**: `GET /health` (fora do prefixo `/api`)

## Autenticacao e cabecalhos

| Cabecalho | Quando | Descricao |
|---|---|---|
| `Authorization: Bearer <token>` | todas as rotas autenticadas | Token opaco emitido por `POST /api/auth/login` |
| `X-Organizacao-Id: <uuid>` | rotas de negocio | Organizacao (tenant) ativa da requisicao |
| `Cookie: exportacate_sessao=<token>` | acesso direto a API | Atalho para o `Bearer` (curl, Swagger, integracoes) |

Regras:

- **Todas** as rotas de negocio exigem sessao valida **e** organizacao ativa.
  Sem credencial => `401`; sem permissao => `403`; sem organizacao ativa =>
  `403`.
- O header `X-Organizacao-Id` **nao** troca o tenant de um usuario: se a
  organizacao informada nao for a que ele pertence, a resposta e `403`. O
  administrador da plataforma e a unica excecao (escolhe qualquer tenant).
- O payload **nunca** escolhe o tenant: `organizacao_id` e campo desconhecido
  em todos os recursos de negocio (`400 VALIDATION_ERROR`).
- Recursos de outra organizacao respondem `404` (e nao `403`): a resposta nao
  revela a existencia de dados alheios.

## Envelope de resposta

Sucesso (recurso unico):

```json
{ "data": { "id": "...", "...": "..." } }
```

Sucesso (colecao paginada):

```json
{
  "data": [ { "id": "..." } ],
  "meta": { "page": 1, "per_page": 20, "total": 42, "total_pages": 3 }
}
```

Erro:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Campo 'nome' e obrigatorio.",
    "details": { "nome": "Campo 'nome' e obrigatorio." }
  }
}
```

### Codigos de erro

| `error.code` | HTTP | Quando ocorre |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Payload invalido (campo obrigatorio, formato, valor fora do intervalo) |
| `UNAUTHORIZED` | 401 | Sessao ausente, invalida, expirada ou revogada |
| `FORBIDDEN` | 403 | Operacao nao permitida (permissao insuficiente, tenant invalido, autoelevacao) |
| `NOT_FOUND` | 404 | Entidade inexistente (tambem para rota inexistente **e** para recurso de outro tenant) |
| `CONFLICT` | 409 | Unicidade violada ou conflito de estado |
| `BUSINESS_RULE_ERROR` | 422 | Regra de negocio violada (ex.: embalar lote reprovado) |
| `INTERNAL_SERVER_ERROR` | 500 | Erro inesperado (detalhes ficam no log, nunca na resposta) |

Erros HTTP gerados pelo Flask (rota inexistente, metodo nao permitido) usam o
mesmo envelope com os codigos `NOT_FOUND`, `METHOD_NOT_ALLOWED`,
`UNSUPPORTED_MEDIA_TYPE` e `HTTP_ERROR`. No corpo da requisicao:

- JSON invalido (nao interpretavel) => `400 BAD_REQUEST`.
- `Content-Type` diferente de `application/json` => `415 UNSUPPORTED_MEDIA_TYPE`.
- JSON valido que nao e um objeto (ex.: lista) => `400 VALIDATION_ERROR`
  (o campo `body` e detalhado em `error.details`).

Violacao de integridade do banco (unicidade) e convertida em `409 CONFLICT`
com mensagem generica (o SQL nunca e exposto).

## Parametros de listagem (comuns)

| Parametro | Tipo | Default | Descricao |
|---|---|---|---|
| `page` | int | 1 | Pagina (1-based) |
| `per_page` | int | 20 | Itens por pagina (max. 100) |
| `sort` | str | varia por recurso | Campo de ordenacao (whitelist) |
| `order` | str | `asc` | `asc` ou `desc` |
| `q` | str | - | Busca textual simples (quando aplicavel) |

Regras de validacao dos parametros:

- `page`/`per_page` invalidos (nao numericos, `page < 1`, `per_page > 100`) =>
  `400 VALIDATION_ERROR`.
- `sort` fora da whitelist do recurso => `400 VALIDATION_ERROR` (a mensagem lista
  os campos aceitos).
- `order` diferente de `asc`/`desc` => `400 VALIDATION_ERROR`.
- Filtros de enumeracao invalidos (ex.: `?status=QUALQUER`, `?cargo=QUALQUER`,
  `?tipo=QUALQUER`, `?status_pagamento=QUALQUER`, `?status_qualidade=QUALQUER`)
  => `400 VALIDATION_ERROR` com o campo invalido em `error.details`.
- Datas de filtro invalidas => `400 VALIDATION_ERROR`.

Whitelists de ordenacao por recurso:

| Recurso | Campos aceitos em `sort` | Default |
|---|---|---|
| `fazendas` | `nome`, `localizacao`, `produtor_responsavel`, `created_at` | `nome` |
| `pomares` | `variedade`, `area_hectares`, `fazenda_id`, `created_at` | `variedade` |
| `lotes` | `data_colheita`, `quantidade_kg`, `variedade`, `pomar_id`, `created_at` | `data_colheita` |
| `inspecoes` | `data_inspecao`, `resultado`, `classificacao`, `percentual_defeitos`, `lote_id`, `inspetor_id`, `created_at` | `data_inspecao` |
| `embalagens` | `tipo`, `peso_total_kg`, `embarque_id`, `created_at`, `updated_at` | `created_at` |
| `embarques` | `data_saida`, `data_prevista_chegada`, `status`, `transportadora`, `responsavel_id`, `created_at`, `updated_at` | `data_saida` |
| `clientes` | `nome`, `pais`, `created_at` | `nome` |
| `pedidos` | `prazo_entrega`, `quantidade_solicitada_kg`, `preco_acordado_por_kg`, `created_at` | `prazo_entrega` |
| `pagamentos` | `data_vencimento`, `valor`, `status`, `created_at` | `data_vencimento` |
| `documentos` | `data_emissao`, `tipo`, `numero`, `created_at` | `data_emissao` |
| `funcionarios` | `nome`, `cargo`, `created_at` | `nome` |

## Convencoes de dominio

- Datas de negocio em `YYYY-MM-DD`. Datas/hora de auditoria em ISO 8601.
- Pesos e quantidades em kg (`*_kg`), 2 casas decimais.
- Precos em USD por kg, 4 casas decimais; `valor_total` = quantidade x preco.
- Enums: `APROVADO`, `REPROVADO`, `PREPARACAO`, `EM_TRANSITO`, `ENTREGUE`,
  `CANCELADO`, `PENDENTE`, `PAGO`, `ATRASADO`, `INSPECTOR`,
  `RESPONSAVEL_EMBARQUE`, `OUTRO`, `CAIXA`, `PALETE`,
  `CERTIFICADO_FITOSSANITARIO`, `INVOICE`, `NOTA_FISCAL`.
- `status_qualidade` de um lote: `APROVADO`, `REPROVADO` ou `NAO_INSPECIONADO`
  (derivado da inspecao mais recente).

## Autenticacao — `/api/auth`

| Metodo | Rota | Auth | Descricao |
|---|---|---|---|
| POST | `/api/auth/login` | - | Autentica. Body: `email`, `senha` |
| POST | `/api/auth/logout` | Bearer | Revoga a sessao corrente |
| GET | `/api/auth/me` | Bearer | Dados do usuario, permissoes e organizacao ativa |
| POST | `/api/auth/senha` | Bearer | Troca de senha. Body: `senha_atual`, `nova_senha` |
| POST | `/api/auth/recuperar-senha` | - | Solicita recuperacao. Body: `email` |
| POST | `/api/auth/redefinir-senha` | - | Redefine a senha. Body: `token`, `nova_senha` |

`POST /api/auth/login` (=> `201`) responde:

```json
{
  "data": {
    "token": "opaque-token",
    "usuario": {
      "id": "...",
      "nome": "Administrador",
      "email": "admin@exemplo.com",
      "ativo": true,
      "deve_trocar_senha": false,
      "ultimo_login_em": "2026-11-29T12:00:00+00:00"
    },
    "cookie": "exportacate_sessao"
  }
}
```

O token e devolvido **uma unica vez** (no login). Nenhum endpoint posterior o
devolve: o frontend o guarda em cookie `HttpOnly`.

`GET /api/auth/me` responde:

```json
{
  "data": {
    "usuario": {
      "id": "...",
      "nome": "Administrador",
      "email": "admin@exemplo.com",
      "deve_trocar_senha": false,
      "ultimo_login_em": "2026-11-29T12:00:00+00:00"
    },
    "organizacao_ativa": { "id": "...", "nome": "Exportacate Comercio", "slug": "exportacate-demo" },
    "organizacoes": [ { "id": "...", "nome": "...", "slug": "..." } ],
    "eh_admin_plataforma": false,
    "permissoes": [ "clientes:ler", "fazendas:gerenciar", "..." ],
    "fazendas": null
  }
}
```

- `organizacao_ativa` e `null` para o administrador da plataforma que ainda
  nao escolheu um tenant.
- `fazendas` e `null` quando o usuario tem **alcance total** de fazendas
  (`ADMIN_ORGANIZACAO`/`GERENTE`); caso contrario, e a lista de ids das
  fazendas autorizadas (vazia quando nao ha nenhuma).

Regras:

- E-mail inexistente, senha errada e conta inativa produzem a **mesma**
  resposta (`401`, “E-mail ou senha invalidos.”) — sem enumeracao de contas.
- A senha minima e de 8 caracteres e nao pode ser trivial (`12345678`,
  `password`, `senha123`, `exportacate`): `400 VALIDATION_ERROR`.
- A troca de senha exige a senha atual (`401` se errada), precisa ser diferente
  da atual (`400`) e **revoga todas as sessoes** do usuario (inclusive a
  atual): o frontend faz um novo login depois da troca.
- A recuperacao de senha responde **sempre** a mesma mensagem; o campo `token`
  vem preenchido **apenas** quando a flag `EXPOR_TOKEN_RECUPERACAO` esta ligada
  (apenas em `TestingConfig` e desenvolvimento) — em producao ele seria
  enviado por e-mail e nunca exposto.
- O token de recuperacao e de uso unico e vale por 2 horas (`401` depois).
- **Troca de senha obrigatoria**: enquanto `deve_trocar_senha` for `true`, as
  rotas de **negocio** respondem `403` com
  `details.deve_trocar_senha = true`. Ficam disponiveis apenas
  `GET /api/auth/me` e `POST /api/auth/senha`.

## Usuarios e vinculos — `/api/usuarios`

| Metodo | Rota | Permissao | Descricao |
|---|---|---|---|
| GET | `/api/usuarios` | `usuarios:ler` | Lista paginada. Filtros: `q`, `ativo` |
| GET | `/api/usuarios/papeis` | `usuarios:ler` | Catalogo de papeis do RBAC |
| POST | `/api/usuarios` | `usuarios:gerenciar` | Cria. Body: `nome`, `email`, `senha`, `papel` |
| GET | `/api/usuarios/{id}` | `usuarios:ler` | Detalhe (inclui `fazendas[]`) |
| PUT | `/api/usuarios/{id}` | `usuarios:gerenciar` | Atualiza. Body: `nome?`, `email?`, `ativo?`, `papel?` |
| DELETE | `/api/usuarios/{id}` | `usuarios:gerenciar` | Desativa o vinculo **na organizacao ativa** e revoga as sessoes dela |
| PUT | `/api/usuarios/{id}/senha` | `usuarios:gerenciar` **+ `ADMIN_ORGANIZACAO`** | Redefine a senha. Body: `senha` |
| GET | `/api/usuarios/{id}/fazendas` | `usuarios:ler` | Vinculos de fazenda |
| POST | `/api/usuarios/{id}/fazendas` | `usuarios:gerenciar` | Vincula fazenda. Body: `fazenda_id`, `papel` |
| DELETE | `/api/usuarios/{id}/fazendas/{fazenda_id}` | `usuarios:gerenciar` | Remove o vinculo |

Payload de um usuario:

```json
{
  "id": "...",
  "nome": "Ana Ribeiro",
  "email": "ana@exemplo.com",
  "ativo": true,
  "deve_trocar_senha": true,
  "ultimo_login_em": null,
  "created_at": "2026-11-29T12:00:00+00:00",
  "papel": "FUNCIONARIO",
  "papel_nome": "Funcionario",
  "escopo_total_fazendas": false,
  "eh_admin_plataforma": false,
  "fazendas": [ { "id": "...", "fazenda_id": "...", "fazenda_nome": "Fazenda Vale Verde", "papel": "INSPETOR" } ]
}
```

Papeis de organizacao: `ADMIN_ORGANIZACAO`, `GERENTE`, `FUNCIONARIO`.
Papeis de fazenda: `GERENTE_FAZENDA`, `OPERADOR`, `INSPETOR`.

Regras:

- As rotas operam **apenas** sobre a organizacao ativa: um administrador de uma
  organizacao nunca enxerga (nem gerencia) usuarios de outra (`404`).
- **Anti-escalacao**: somente quem ja e `ADMIN_ORGANIZACAO` (ou o
  administrador da plataforma) pode criar ou conceder o papel
  `ADMIN_ORGANIZACAO` — inclusive a si mesmo (`403`).
- Um vinculo de fazenda concede **apenas** permissoes de escopo FAZENDA; ele
  nunca concede poderes de organizacao (usuarios, pedidos, pagamentos,
  documentos...). A fazenda informada precisa pertencer a organizacao ativa
  (`404`).
- A organizacao nao pode ficar sem administrador ativo: desativar (ou rebaixar)
  o unico `ADMIN_ORGANIZACAO` devolve `409`. Rebaixar um administrador exige
  que quem age seja `ADMIN_ORGANIZACAO` (`403`).
- Ao criar um usuario, a senha e **obrigatoria** e o usuario nasce com
  `deve_trocar_senha = true`.
- Nao existe rota que crie o vinculo de administrador da **plataforma**: ele e
  criado apenas pela CLI (`python -m app.cli admin-plataforma`).
- **A senha e uma credencial global** (tabela `usuario`): a mesma senha vale
  em todas as organizacoes do usuario. Por isso:
  - somente o `ADMIN_ORGANIZACAO` (ou o administrador da plataforma) redefine
    a senha de **terceiros** — um `GERENTE` recebe `403`;
  - a redefinicao e recusada (`409`) quando o alvo participa de **outra**
    organizacao ativa: a credencial nao pode ser isolada por tenant.
- **A desativacao e por organizacao**: `DELETE /api/usuarios/{id}` desativa o
  vinculo (e os vinculos de fazenda) **na organizacao ativa** e revoga apenas
  as sessoes abertas nela. Um usuario compartilhado entre tenants continua
  usando as demais organizacoes. O flag global `usuario.ativo` so e desligado
  quando o usuario nao participa de nenhuma outra organizacao.
- O e-mail e unico **sem distincao de caixa** (`Ana@x.com` = `ana@x.com`).

## Organizacoes (plataforma) — `/api/organizacoes`

| Metodo | Rota | Permissao | Descricao |
|---|---|---|---|
| GET | `/api/organizacoes` | vinculo de plataforma | Lista as organizacoes cadastradas |

Restrito ao administrador da plataforma: o administrador de uma organizacao
recebe `403`.

Esta rota **nao exige organizacao ativa** — e justamente ela que permite ao
administrador da plataforma escolher o tenant (header `X-Organizacao-Id`) com
que vai operar. As rotas de negocio, sim, exigem o tenant escolhido (`403`
sem ele).

## Atribuicao de inspecao — `/api/atribuicoes`

| Metodo | Rota | Permissao | Descricao |
|---|---|---|---|
| GET | `/api/atribuicoes` | `atribuicoes:ler` | Lista paginada. Filtros: `lote_id`, `responsavel_id`, `status` |
| GET | `/api/atribuicoes/responsaveis` | `inspecoes:atribuir` | Usuarios elegiveis como responsavel. Filtro opcional `lote_id` |
| POST | `/api/atribuicoes` | `inspecoes:atribuir` | Cria. Body: `lote_id`, `responsavel_id`, `prazo?`, `observacoes?` |
| GET | `/api/atribuicoes/{id}` | `atribuicoes:ler` | Detalhe |
| POST | `/api/atribuicoes/{id}/concluir` | `atribuicoes:concluir` | Conclui. Body: `inspecao_id?` |
| POST | `/api/atribuicoes/{id}/cancelar` | `inspecoes:atribuir` | Cancela. Body: `motivo?` |

Payload:

```json
{
  "id": "...",
  "organizacao_id": "...",
  "lote_id": "...",
  "responsavel_id": "...",
  "responsavel_nome": "Ana Ribeiro",
  "atribuida_por_id": "...",
  "atribuida_por_nome": "Administrador",
  "status": "PENDENTE",
  "prazo": "2026-12-01",
  "conclusao_em": null,
  "inspecao_id": null,
  "observacoes": null,
  "created_at": "2026-11-29T12:00:00+00:00"
}
```

Regras:

- O responsavel precisa pertencer a organizacao do lote (`403`) e, quando nao
  tem alcance total de fazendas, ter vinculo com a fazenda do lote (`403`).
- Ja existe uma atribuicao do mesmo lote para o mesmo responsavel => `409`.
- Somente o responsavel (ou quem tem `inspecoes:gerenciar`) conclui a
  atribuicao; uma atribuicao ja concluida ou cancelada => `409`.
- `prazo` e uma data no formato `YYYY-MM-DD`; data invalida => `400`.
- A inspecao informada em `concluir` precisa pertencer ao **mesmo lote** da
  atribuicao (`400` caso contrario).
- Status possiveis: `PENDENTE`, `CONCLUIDA`, `CANCELADA`.

`GET /api/atribuicoes/responsaveis` devolve os usuarios que podem receber a
tarefa — por isso **nao** exige `usuarios:ler` (quem atribui nem sempre pode
gerenciar usuarios). O payload e **minimo** e **nao** inclui o e-mail (evita
expor dados de contato de quem nao administra usuarios):

```json
{
  "data": [
    {
      "id": "...",
      "nome": "Ana Ribeiro",
      "papel": "FUNCIONARIO",
      "escopo_total_fazendas": false,
      "fazendas": [ { "fazenda_id": "...", "fazenda_nome": "Fazenda Vale Verde" } ]
    }
  ]
}
```

Com `lote_id`, entram apenas quem tem alcance total de fazendas ou vinculo
ativo com a fazenda daquele lote. Sem o filtro, entram quem tem alcance total
ou pelo menos um vinculo de fazenda ativo.

## Fazenda — `/api/fazendas`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/fazendas` | Lista paginada. Filtros: `q` (nome/localizacao), `produtor_responsavel` |
| POST | `/api/fazendas` | Cria. Body: `nome`, `localizacao`, `produtor_responsavel` |
| GET | `/api/fazendas/{id}` | Detalhe (inclui `pomares_count`, `lotes_count`) |
| PUT | `/api/fazendas/{id}` | Atualiza (campos enviados sao atualizados) |
| DELETE | `/api/fazendas/{id}` | Exclui; `409` se houver pomares/lotes vinculados |
| GET | `/api/fazendas/{id}/pomares` | Pomares da fazenda |
| GET | `/api/fazendas/{id}/lotes` | Lotes de colheita dos pomares da fazenda |
| GET | `/api/fazendas/{id}/resumo` | Producao consolidada da fazenda |

## Pomar — `/api/pomares`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/pomares` | Lista. Filtros: `fazenda_id`, `variedade`, `q` |
| POST | `/api/pomares` | Cria. Body: `fazenda_id`, `variedade`, `area_hectares` |
| GET | `/api/pomares/{id}` | Detalhe (inclui `fazenda_nome`, `lotes_count`) |
| PUT | `/api/pomares/{id}` | Atualiza |
| DELETE | `/api/pomares/{id}` | Exclui; `409` se houver lotes vinculados |
| GET | `/api/pomares/{id}/lotes` | Lotes do pomar |

Regras: `area_hectares` deve ser maior que zero (`400`); uma fazenda nao pode
ter dois pomares da mesma variedade (`409`, garantido pelo servico e por uma
restricao `UNIQUE` no banco).

## Lote de colheita — `/api/lotes`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/lotes` | Lista. Filtros: `pomar_id`, `fazenda_id`, `variedade`, `status_qualidade`, `data_inicio`, `data_fim`, `q` |
| POST | `/api/lotes` | Cria. Body: `pomar_id`, `data_colheita`, `quantidade_kg`, `variedade?` (default: variedade do pomar) |
| GET | `/api/lotes/{id}` | Detalhe (inclui `status_qualidade`, `quantidade_embalada_kg`, `quantidade_disponivel_kg`) |
| PUT | `/api/lotes/{id}` | Atualiza (nao permite alterar quantidade abaixo do ja embalado) |
| DELETE | `/api/lotes/{id}` | Exclui; `409` se houver inspecoes ou embalagens vinculadas |
| GET | `/api/lotes/{id}/inspecoes` | Historico de inspecoes do lote |
| GET | `/api/lotes/{id}/embalagens` | Embalagens que contem o lote |
| GET | `/api/lotes/{id}/historico` | Linha do tempo: pomar -> inspecoes -> embalagens -> embarques |

**Lote ja embalado:** com quantidade embalada maior que zero, `pomar_id`,
`data_colheita` e `variedade` nao podem ser alterados (`422`) — a origem da
carga e historico. A `quantidade_kg` so pode ser corrigida **para baixo**, ate
o valor ja embalado; aumenta-la retorna `422` (criaria disponibilidade
fantasma, permitindo re-embalar a mesma colheita em outra carga).

## Inspecao de qualidade — `/api/inspecoes`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/inspecoes` | Lista. Filtros: `lote_id`, `inspetor_id`, `resultado`, `data_inicio`, `data_fim` |
| POST | `/api/inspecoes` | Cria. Body: `lote_id`, `inspetor_id`, `classificacao`, `percentual_defeitos`, `resultado`, `data_inspecao`, `observacoes?` |
| GET | `/api/inspecoes/{id}` | Detalhe (inclui `inspetor_nome`) |
| PUT | `/api/inspecoes/{id}` | Atualiza (nao permite reclassificar um lote ja embalado) |
| DELETE | `/api/inspecoes/{id}` | Exclui |
| GET | `/api/inspecoes/{id}/lote` | Lote inspecionado |

Regras: `percentual_defeitos` entre 0 e 100 (`400` fora do intervalo); o
inspetor precisa ter cargo `INSPECTOR` (`422` caso contrario); reprovar um lote
ja embalado retorna `422`; reclassificar ou excluir a inspecao de um lote ja
embalado retorna `422` (a rastreabilidade e preservada). Alterar
`data_inspecao` ou mover a inspecao para outro lote tambem retorna `422` quando
o lote ja foi embalado (a data define qual e a inspecao mais recente e, portanto,
o status de qualidade do lote).
**Criar** uma inspecao em lote ja embalado tambem retorna `422`: uma nova
inspecao mudaria o status derivado do lote e o historico de qualidade da carga
ja embarcada.
Em lote ja embalado, tambem nao podem ser alterados `classificacao`,
`percentual_defeitos` nem `inspetor_id` (`422`): o registro de qualidade e a
autoria da inspecao sao historico da carga embarcada. `observacoes` continua
livre.

## Embalagem — `/api/embalagens`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/embalagens` | Lista. Filtros: `embarque_id`, `tipo` |
| POST | `/api/embalagens` | Cria. Body: `embarque_id`, `tipo`, `peso_total_kg?`, `quantidade_unidades?`, `lotes?: [{lote_id, quantidade_kg}]` |
| GET | `/api/embalagens/{id}` | Detalhe (inclui `lotes[]`, `rastreabilidade`) |
| PUT | `/api/embalagens/{id}` | Atualiza. Body: `tipo?`, `peso_total_kg?`, `quantidade_unidades?` |
| DELETE | `/api/embalagens/{id}` | Exclui |
| POST | `/api/embalagens/{id}/lotes` | Adiciona lote. Body: `lote_id`, `quantidade_kg` |
| DELETE | `/api/embalagens/{id}/lotes/{lote_id}` | Remove lote da embalagem |
| GET | `/api/embalagens/{id}/rastreabilidade` | Rastreabilidade da embalagem (lotes, inspecoes, embarque) |

Regras: so lotes **aprovados** podem ser embalados; a soma das quantidades do
lote nao pode ultrapassar `quantidade_kg` do lote; `peso_total_kg` e sempre
recalculado a partir da soma dos lotes (`422` se informado valor divergente);
`quantidade_unidades` so e aceito para `PALETE` (`400` em `CAIXA`).
Excluir uma embalagem cujo embarque ja saiu do status `PREPARACAO` => `409`.

**Carga despachada:** criar, editar, excluir ou recompor (adicionar/remover
lote) uma embalagem de um embarque que ja saiu de `PREPARACAO` => `409`: o peso
e o conteudo da carga sao o historico do embarque. Alem disso, nenhuma
recomposicao pode deixar a quantidade atendida do embarque maior que o peso
embalado (`422`).
O `PUT` nao aceita `embarque_id` nem `lotes` (`400 VALIDATION_ERROR`): a
embalagem nao e transferivel entre embarques e os lotes tem sub-recursos
proprios (`POST`/`DELETE /api/embalagens/{id}/lotes`).

## Embarque — `/api/embarques`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/embarques` | Lista. Filtros: `status`, `responsavel_id`, `transportadora`, `data_inicio`, `data_fim` |
| POST | `/api/embarques` | Cria. Body: `data_saida`, `transportadora`, `responsavel_id`, `data_prevista_chegada?`, `navio_rota?`, `status?`, `observacoes?`, `pedidos?: [{pedido_id, quantidade_atendida_kg}]` |
| GET | `/api/embarques/{id}` | Detalhe (inclui `peso_total_kg`, `pedidos[]`, `embalagens_count`, `documentos_count`) |
| PUT | `/api/embarques/{id}` | Atualiza (sem `status`) |
| DELETE | `/api/embarques/{id}` | Exclui (nao permitido se ja houver pedido atendido) |
| POST | `/api/embarques/{id}/status` | Transicao de status. Body: `status` |
| POST | `/api/embarques/{id}/pedidos` | Vincula pedido. Body: `pedido_id`, `quantidade_atendida_kg` |
| DELETE | `/api/embarques/{id}/pedidos/{pedido_id}` | Remove vinculo |
| GET | `/api/embarques/{id}/embalagens` | Embalagens do embarque |
| GET | `/api/embarques/{id}/documentos` | Documentos do embarque |

Regras: responsavel precisa ter cargo `RESPONSAVEL_EMBARQUE`;
`data_prevista_chegada` >= `data_saida`; transicoes de status validas:
`PREPARACAO -> EM_TRANSITO -> ENTREGUE`, `PREPARACAO|EM_TRANSITO -> CANCELADO`;
a quantidade atendida nao pode ultrapassar a quantidade solicitada do pedido nem
o peso total embalado do embarque.
Excluir um embarque que ja saiu de `PREPARACAO`, ou que ainda tenha pedidos,
embalagens ou documentos vinculados, => `409`.
Ao criar um embarque com `pedidos[]`, o limite de peso embalado **nao** e
aplicado (ainda nao existem embalagens); ele passa a valer em
`POST /api/embarques/{id}/pedidos`.

**Status:** todo embarque nasce em `PREPARACAO`. No `POST`, enviar
`status` diferente de `PREPARACAO` => `422`; no `PUT`, enviar `status` =>
`400 VALIDATION_ERROR` (a transicao tem endpoint proprio:
`POST /api/embarques/{id}/status`, que valida a maquina de transicoes).

**Carga despachada:** depois que o embarque sai de `PREPARACAO` ele e
imutavel. Editar o embarque (`PUT`), vincular um pedido
(`POST /api/embarques/{id}/pedidos`) ou remover um vinculo
(`DELETE /api/embarques/{id}/pedidos/{pedido_id}`) => `409 CONFLICT`: a
composicao da carga (peso, lotes, documentos e quantidade atendida por pedido)
e o historico do embarque. Reenviar o mesmo status no endpoint de transicao nao
e erro (`200`, operacao sem efeito).
O `PUT` nao aceita `pedidos` (`400 VALIDATION_ERROR`): o vinculo de pedidos tem
sub-recurso proprio.

## Cliente importador — `/api/clientes`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/clientes` | Lista. Filtros: `pais`, `q` |
| POST | `/api/clientes` | Cria. Body: `nome`, `pais`, `contato_nome?`, `contato_email?`, `contato_telefone?`, `endereco?` |
| GET | `/api/clientes/{id}` | Detalhe (inclui `pedidos_count`) |
| PUT | `/api/clientes/{id}` | Atualiza |
| DELETE | `/api/clientes/{id}` | Exclui; `409` se houver pedidos |
| GET | `/api/clientes/{id}/pedidos` | Pedidos do cliente |

## Pedido — `/api/pedidos`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/pedidos` | Lista. Filtros: `cliente_id`, `status_pagamento`, `prazo_inicio`, `prazo_fim` |
| POST | `/api/pedidos` | Cria. Body: `cliente_id`, `quantidade_solicitada_kg`, `preco_acordado_por_kg`, `prazo_entrega` |
| GET | `/api/pedidos/{id}` | Detalhe (inclui `valor_total`, `quantidade_atendida_kg`, `saldo_kg`, `pagamento`) |
| PUT | `/api/pedidos/{id}` | Atualiza (nao permite reduzir abaixo do ja atendido) |
| DELETE | `/api/pedidos/{id}` | Exclui; `409` se houver pagamento ou embarques |
| GET | `/api/pedidos/{id}/embarques` | Embarques que atendem o pedido |
| GET | `/api/pedidos/{id}/pagamento` | Pagamento do pedido (404 se nao existir) |

Regras: `quantidade_solicitada_kg > 0`, `preco_acordado_por_kg > 0`,
`prazo_entrega` >= data de criacao (`422` se no passado); um pedido tem no maximo
um pagamento; nao e possivel reduzir `quantidade_solicitada_kg` abaixo do que ja
foi atendido (`422`).
O teto financeiro tambem vale na edicao: se o pedido tiver pagamento vinculado,
o novo `valor_total` (quantidade x preco) nao pode ficar abaixo do valor do
pagamento — a operacao retorna `422 BUSINESS_RULE_ERROR` (o pagamento e o
limite, e nao o preco acordado).
O filtro `status_pagamento` usa o mesmo criterio canonico de atraso de
`/api/pagamentos`: `PENDENTE` = em aberto e ainda nao vencido, `ATRASADO` =
vencido (ou marcado como atrasado), `PAGO` = quitado.

## Pagamento — `/api/pagamentos`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/pagamentos` | Lista. Filtros: `status`, `pedido_id`, `vencimento_inicio`, `vencimento_fim` |
| POST | `/api/pagamentos` | Cria. Body: `pedido_id`, `valor`, `data_vencimento`, `status?`, `forma_pagamento?`, `observacoes?`, `data_pagamento?` |
| GET | `/api/pagamentos/{id}` | Detalhe (inclui `dias_atraso`, `valor_total_pedido`) |
| PUT | `/api/pagamentos/{id}` | Atualiza (inclui `status?`, respeitando as transicoes) |
| DELETE | `/api/pagamentos/{id}` | Exclui |
| POST | `/api/pagamentos/{id}/status` | Altera status. Body: `status`, `data_pagamento?` |

Regras: um pagamento por pedido (`409`); `valor` nao pode ultrapassar o valor
total do pedido; `PAGO` exige `data_pagamento`; `PENDENTE`/`ATRASADO` nao
aceitam `data_pagamento`.
Excluir um pagamento com status `PAGO` => `409` (somente pagamentos em aberto
podem ser removidos).
Transicoes de status: `PENDENTE -> PAGO | ATRASADO`, `ATRASADO -> PAGO`;
qualquer outra transicao => `422`.
O `PUT` com `status` respeita a mesma maquina de estados do endpoint
`POST /api/pagamentos/{id}/status`: nao e possivel "desquitar" um pagamento
`PAGO` (nem voltar para `PENDENTE`/`ATRASADO`) — a tentativa retorna `422`
(`BUSINESS_RULE_ERROR`). O campo `atrasado` e `dias_atraso` da resposta sao
calculados pelo vencimento: um pagamento esta atrasado quando nao esta `PAGO`
e a `data_vencimento` ja passou. Os mesmos campos aparecem no pagamento
aninhado em `/api/pedidos` e em `/api/pedidos/{id}/pagamento`.

**Imutabilidade do quitado:** em um pagamento com status `PAGO`, o `valor` e o
`data_vencimento` nao podem ser alterados (`422 BUSINESS_RULE_ERROR`); a data
de pagamento continua ajustavel (correcao de lancamento), mas nunca pode ser
futura (`400 VALIDATION_ERROR`). `forma_pagamento` e `observacoes` permanecem
livres.

**`data_pagamento`:** o campo so existe em pagamentos `PAGO`. Enviá-lo em um
pagamento em aberto (em qualquer combinacao de campos) retorna
`400 VALIDATION_ERROR`; quando o status muda para `PAGO` no mesmo request, a
data informada e usada (ou a data de hoje, se omitida).

**Filtro `status`:** `PAGO` filtra pelo status gravado; `PENDENTE` filtra os
pagamentos em aberto que ainda nao venceram; `ATRASADO` filtra pelo criterio
canonico de atraso (nao `PAGO` **e** `data_vencimento` vencida) e inclui
tambem os pagamentos marcados manualmente como `ATRASADO`. Os tres filtros sao
disjuntos e cobrem todos os pagamentos.
O `PUT` nao aceita `pedido_id` (`400 VALIDATION_ERROR`): o pagamento pertence
ao pedido e nao pode ser transferido.

## Documento de exportacao — `/api/documentos`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/documentos` | Lista. Filtros: `embarque_id`, `tipo` |
| POST | `/api/documentos` | Cria. Body: `embarque_id`, `tipo`, `numero`, `data_emissao`, `data_validade?`, `arquivo_url?` |
| GET | `/api/documentos/{id}` | Detalhe |
| PUT | `/api/documentos/{id}` | Atualiza |
| DELETE | `/api/documentos/{id}` | Exclui; `409` se o embarque ja saiu |
| GET | `/api/documentos/{id}/embarque` | Embarque do documento |

Regras: `data_validade` >= `data_emissao`; numero unico por tipo (`409`);
`arquivo_url`, quando informada, deve ser uma URL iniciada por `http://` ou
`https://` — outros esquemas (ex.: `javascript:`) sao rejeitados com `400`
(`VALIDATION_ERROR`).
Documentos de um embarque que ja saiu (status diferente de `PREPARACAO`) nao
podem ser criados, alterados, transferidos para outro embarque nem excluidos:
a operacao retorna `409` (`CONFLICT`) para preservar a integridade da carga ja
despachada.

## Funcionario — `/api/funcionarios`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/funcionarios` | Lista. Filtros: `cargo`, `q` |
| POST | `/api/funcionarios` | Cria. Body: `nome`, `cargo`, `email?`, `telefone?` |
| GET | `/api/funcionarios/{id}` | Detalhe (inclui `inspecoes_count`, `embarques_count`) |
| PUT | `/api/funcionarios/{id}` | Atualiza |
| DELETE | `/api/funcionarios/{id}` | Exclui; `409` se houver inspecoes ou embarques |
| GET | `/api/funcionarios/{id}/inspecoes` | Inspecoes realizadas |
| GET | `/api/funcionarios/{id}/embarques` | Embarques sob responsabilidade |

Regras: `email` unico quando informado; cargo nao pode mudar para
`INSPECTOR`/`RESPONSAVEL_EMBARQUE` se o funcionario ja atua com o cargo
anterior (`422`).
Concretamente: um inspetor que ja registrou inspecoes e um responsavel que ja
tem embarques sob sua responsabilidade nao podem ter o cargo alterado (`422`);
funcionarios sem historico podem trocar de cargo livremente.

## Dashboard — `/api/dashboard`

| Metodo | Rota | Descricao |
|---|---|---|
| GET | `/api/dashboard/resumo` | Indicadores gerais (ver abaixo) |
| GET | `/api/dashboard/producao` | Producao por fazenda e pomar. Filtro: `fazenda_id` |
| GET | `/api/dashboard/pedidos` | Pedidos em andamento por cliente |
| GET | `/api/dashboard/embarques` | Embarques pendentes, em transito e entregues |
| GET | `/api/dashboard/pagamentos` | Pagamentos pendentes, atrasados e pagos |

`GET /api/dashboard/resumo` retorna:

```json
{
  "data": {
    "producao": { "total_lotes": 5, "quantidade_colhida_kg": 5550.0, "lotes_aprovados": 4, "lotes_reprovados": 1, "quantidade_aprovada_kg": 4750.0 },
    "embalagem": { "quantidade_embalada_kg": 3900.0, "quantidade_disponivel_kg": 850.0 },
    "pedidos": { "total": 3, "em_andamento": 2, "atendidos": 1, "valor_total_usd": 0.0 },
    "embarques": { "total": 2, "pendentes": 1, "em_transito": 0, "entregues": 1, "cancelados": 0 },
    "documentacao": { "total": 6, "embarques_sem_documentacao": 0 },
    "pagamentos": { "total": 3, "pendentes": 1, "atrasados": 0, "pagos": 2, "valor_pendente_usd": 0.0 }
  }
}
```

Todos os valores sao calculados sobre os dados reais do banco (nenhum numero
ficticio).

**Criterio canonico de atraso (bloco `pagamentos`):** o mesmo criterio de
`/api/pagamentos` e `/api/pedidos` — um pagamento esta `atrasado` quando **nao**
esta `PAGO` **e** sua `data_vencimento` ja passou. Com isso as tres situacoes
sao disjuntas e completas:

- `pagos`: status gravado `PAGO`;
- `atrasados`: pagamentos em aberto com vencimento vencido;
- `pendentes`: complemento canonico — pagamentos em aberto que ainda nao
  venceram.

Consequencia: `total = pendentes + atrasados + pagos` (identidade valida para o
bloco `pagamentos` do `/api/dashboard/resumo` e para a `contagem` do
`/api/dashboard/pagamentos`). `valor_pendente_usd` soma apenas o que esta em
aberto (pendentes + atrasados).

`GET /api/dashboard/pagamentos` retorna:

```json
{
  "data": {
    "contagem": { "total": 3, "pendentes": 1, "atrasados": 0, "pagos": 2 },
    "valor_pendente_usd": 0.0,
    "valor_pago_usd": 0.0,
    "pagamentos": [
      {
        "pagamento_id": "...",
        "pedido_id": "...",
        "cliente_nome": "...",
        "valor": 0.0,
        "status": "PENDENTE",
        "data_vencimento": "2026-01-01",
        "data_pagamento": null,
        "dias_atraso": 0,
        "atrasado": false
      }
    ]
  }
}
```

O campo `atrasado` de cada item e o `dias_atraso` seguem o mesmo criterio
canonico acima; `dias_atraso` e `0` para pagamentos que nao estao atrasados.

## Permissoes por rota (matriz RBAC)

A matriz completa papel → permissoes vive em `backend/app/auth/permissions.py`
(fonte de verdade, versionada em codigo). A tabela abaixo e o resumo por rota.

| Recurso | Leitura | Escrita |
|---|---|---|
| `/api/fazendas` | `fazendas:ler` | `fazendas:gerenciar` |
| `/api/pomares` | `pomares:ler` | `pomares:gerenciar` |
| `/api/lotes` | `lotes:ler` | `lotes:gerenciar` |
| `/api/inspecoes` | `inspecoes:ler` | `inspecoes:registrar` (criar) / `inspecoes:gerenciar` (editar, excluir) |
| `/api/atribuicoes` | `atribuicoes:ler` | `inspecoes:atribuir` (criar/cancelar) / `atribuicoes:concluir` (concluir) |
| `/api/embalagens` | `embalagens:ler` | `embalagens:gerenciar` |
| `/api/embarques` | `embarques:ler` | `embarques:gerenciar` |
| `/api/documentos` | `documentos:ler` | `documentos:gerenciar` |
| `/api/clientes` | `clientes:ler` | `clientes:gerenciar` |
| `/api/pedidos` | `pedidos:ler` | `pedidos:gerenciar` |
| `/api/pagamentos` | `pagamentos:ler` | `pagamentos:gerenciar` |
| `/api/funcionarios` | `funcionarios:ler` | `funcionarios:gerenciar` |
| `/api/usuarios` | `usuarios:ler` | `usuarios:gerenciar` (a redefinicao de senha exige **tambem** `ADMIN_ORGANIZACAO`) |
| `/api/dashboard` | `dashboard:ler` | - |
| `/api/organizacoes` | vinculo de plataforma (sem tenant ativo) | - |

Escopo de fazenda (aplicado a `fazendas`, `pomares`, `lotes`, `inspecoes` e
`atribuicoes`): o usuario com papel de organizacao `ADMIN_ORGANIZACAO` ou
`GERENTE` ve todas as fazendas da organizacao; os demais veem **apenas** as
fazendas vinculadas (`UsuarioFazenda`).
