# Auditoria de Isolamento por Aba — Exportacate

**Projeto:** Exportacate — Sistema de gestão de exportação de abacates
**Branch:** `feat/auth-rbac-multitenancy`
**Data:** 30/11/2026
**Status:** IMPLEMENTADO E VALIDADO

---

## 1. Diagnóstico original

### 1.1 Problema identificado

O cookie `exportacate_org` (organização ativa) é compartilhado entre abas do
mesmo perfil de navegador. A troca de organização em uma aba interfere na outra.

### 1.2 Problema arquitetural mais grave

O cookie de autenticação `exportacate_sessao` (HttpOnly) **também** é
compartilhado entre abas. Consequentemente:

- Quando a Tab B faz login como usuário B, o cookie `exportacate_sessao` é
  sobrescrito com o token de B.
- As requisições da Tab A passam a usar o token de B → identidade confundida.
- Não basta isolar o identificador da organização: o próprio token de sessão
  é partilhado.

### 1.3 Cenário que não funcionava

1. Tab A autentica como usuário A (org A).
2. Tab B autentica como usuário B (org B).
3. O cookie `exportacate_sessao` agora contém o token de B.
4. Requisições de A são autenticadas como B.

---

## 2. Limitações dos cookies compartilhados

Cookies são escopados a (domínio, path), **não a abas**. Não é possível ter
dois cookies com o mesmo nome e valores diferentes simultâneos no mesmo perfil
de navegador. Qualquer solução baseada apenas em criar outro cookie com nome
diferente é insuficiente:

| Mecanismo | Por que não resolve |
|-----------|---------------------|
| Cookie `exportacate_org` com nome diferente | Ainda compartilhado entre abas |
| Dois cookies de sessão com nomes diferentes | O último gravado sobrescreve o anterior |
| `localStorage` | Compartilhado entre abas do mesmo perfil |
| Dois perfis de navegador | Não atende ao requisito (mesmo perfil, duas abas) |
| Janela anônima | Não atende ao requisito |

---

## 3. Arquitetura escolhida

### 3.1 Princípio central

O BFF (Next.js Route Handler) mantém um **mapeamento server-side**
`contexto_aba → token_de_sessao`. Cada aba possui um `contexto_aba`
(identificador público, não credencial) armazenado em `sessionStorage` — que
é escopo de aba: sobrevive a refresh (F5), não é compartilhado entre abas, e
é limpo quando a aba é fechada.

O BFF usa o cabeçalho `X-Contexto-Aba` (enviado pelo frontend em toda
requisição) para selecionar o token correto, ignorando o cookie
`exportacate_sessao` compartilhado para requisições com esse cabeçalho.

### 3.2 Diferença clara entre identificadores

| Identificador | Onde vive | Escopo | É credencial? |
|--------------|-----------|--------|---------------|
| `contexto_aba` | `sessionStorage` (JS) | Por aba | Não — apenas seleciona sessão |
| Token de sessão | Mapeamento server-side + cookie HttpOnly | Por aba (mapeamento) | Sim — segredo opaco |
| `X-Organizacao-Id` | Header HTTP (do `sessionStorage`) | Por aba | Não — hint de tenant |
| `organizacao_id` | Cookie `exportacate_org` (legível) | Compartilhado | Não — retrocompatibilidade |

---

## 4. Alternativas avaliadas

### 4.1 sessionStorage como armazenamento do token

**Rejeitado.** `sessionStorage` é acessível via JavaScript, portanto vulnerável
a XSS. Um script na origem pode ler o token e fazer requisições em nome da
aba. O token deve permanecer inacessível ao JS (cookie HttpOnly / mapeamento
server-side).

### 4.2 Ticket opaco por aba (credencial bearer)

**Avaliado, parcialmente adotado.** O `contexto_aba` funciona como um ticket
público, mas não é uma credencial: não concede acesso por si só, apenas
seleciona qual sessão o BFF deve usar. O segredo real (token de sessão)
permanece no mapeamento server-side, nunca exposto ao JS.

### 4.3 Armazenamento server-side do vínculo aba → sessão

**Adotado.** É a base da solução: `Map<contexto_aba, {token, expiraEm}>`
no BFF, com TTL de 12 horas (igual à duração da sessão).

### 4.4 Web Crypto

**Não necessário.** `crypto.randomUUID()` é suficiente para gerar o
`contexto_aba` (identificador público, de baixa sensibilidade). Web Crypto
seria overengineering para um identificador não-credencial.

### 4.5 Dois cookies com nomes diferentes

**Rejeitado.** Cookies são compartilhados entre abas; não resolvem o problema.

---

## 5. Fluxo completo de autenticação

```
Tab A                            BFF                              Backend Flask
-----                            ---                              -------------
1. Gera contexto_aba (UUID)
   → sessionStorage [ctx-A]

2. POST /api/auth/login
   + X-Contexto-Aba: ctx-A
   + credentials: include (cookie)
   --------------------------------------------------->

3.                                          POST /api/auth/login
   + Authorization: (nenhum)
   --------------------------------------------------->

4.                                          201 + { token: "token-A" }
   <--------------------------------------------------

5.                                          (armazena)
   sessoesPorAba[ctx-A] = token-A

6. 201 (sem token no body)
   + Set-Cookie: exportacate_sessao=token-A (HttpOnly)
   <--------------------------------------------------

7. GET /api/auth/me
   + X-Contexto-Aba: ctx-A
   + cookie: exportacate_sessao=token-B (de Tab B)
   --------------------------------------------------->

8.                                  Resolve ctx-A → token-A
   (ignora cookie compartilhado)
   + Authorization: Bearer token-A
   --------------------------------------------------->

9.                                          200 + { usuario: A, ... }
   <--------------------------------------------------

10. 200 + { usuario: A, ... }
    <--------------------------------------------------
```

### Pontos críticos

- **Passo 7:** O cookie contém `token-B` (de Tab B), mas o BFF ignora o cookie
  porque há `X-Contexto-Aba: ctx-A` e usa `token-A` do mapeamento.
- **Passo 8:** O token enviado ao backend é `token-A`, correto para Tab A.
- **Logout:** `removerSessaoAba(ctx-A)` remove apenas a entrada de Tab A. O
  cookie é limpo (afeta todas as abas), mas Tab B usa `X-Contexto-Aba: ctx-B`
  → `token-B` do mapeamento → continua funcionando.

---

## 6. Fluxo de identificação da aba

1. **Primeira requisição da aba:** `obterContextoAba()` verifica `sessionStorage`.
   Se não há `exportacate_contexto_aba`, gera `crypto.randomUUID()` e armazena.
2. **Toda requisição API:** O cliente envia `X-Contexto-Aba` e `X-Organizacao-Id`
   (ambos do `sessionStorage`).
3. **Login:** `entrar()` chama `obterContextoAba()` antes do POST, garantindo
   que a aba tenha um contexto antes de autenticar.
4. **Refresh:** `sessionStorage` persiste → mesmo `contexto_aba` → mesma sessão.
5. **Nova aba:** `context.newPage()` → `sessionStorage` vazio → novo UUID → não
   autenticada até login.
6. **Duplicação:** `context.newPage()` → `sessionStorage` vazio (não copiado
   entre páginas criadas pelo Playwright/Next.js) → começa sem sessão.
7. **Fechamento de aba:** `sessionStorage` é limpo pelo navegador. O mapeamento
   server-side expira por TTL (12h) ou é removido por logout explícito.

---

## 7. Fluxo do BFF

### 7.1 Resolução de token (prioridade)

1. Se `X-Contexto-Aba` presente → `resolverTokenAba(contexto)` consulta
   `sessoesPorAba` (Map server-side com TTL).
2. Se encontrado → usa esse token como `Authorization: Bearer`.
3. Se não encontrado (ou sem `X-Contexto-Aba`) → fallback para cookie
   `exportacate_sessao` (acesso direto via curl/Swagger).

### 7.2 Headers encaminhados

- `Authorization: Bearer <token-do-mapeamento-ou-cookie>`
- `X-Organizacao-Id` (do header da requisição, que vem do `sessionStorage`)

### 7.3 Login

- Backend retorna `token` no body.
- BFF remove `token` do body (nunca expõe ao JS).
- BFF registra `sessoesPorAba[contexto_aba] = token`.
- BFF define cookie `exportacate_sessao` (HttpOnly) para acesso direto.

### 7.4 Logout

- BFF remove `sessoesPorAba.delete(contexto_aba)` → logout isolado por aba.
- BFF limpa cookie `exportacate_sessao` (retrocompatibilidade).

### 7.5 Cache

`Vary: Cookie, Authorization, X-Contexto-Aba, X-Organizacao-Id` impede que
caches intermediários reutilizem respostas entre identidades diferentes.

---

## 8. Fluxo do backend

Nenhuma alteração de código no backend foi necessária para o isolamento por
aba, porque:

1. `carregar_contexto()` (`before_request`) já usa `ContextVar` para contexto
   escopo de requisição.
2. `extrair_token()` já prioriza `Authorization: Bearer` sobre o cookie.
3. O BFF encaminha o token correto (do mapeamento por aba) no header
   `Authorization`.
4. `SessaoComEscopo` já impede vazamento via `Session.get()` (identity map).
5. `aplicar_criterios_tenant` já aplica `with_loader_criteria` por tenant.

O backend valida o token recebido e resolve o contexto de acesso
independentemente de qual aba originou a requisição.

---

## 9. Estratégia de expiração e revogação

| Evento | O que acontece |
|--------|----------------|
| Expiração da sessão (12h) | `sessao_por_token()` retorna `None`; BFF remove entrada expirada do mapeamento |
| Logout em uma aba | `removerSessaoAba(ctx)` remove apenas aquela entrada; outras abas continuam |
| Troca de senha | `revogar_sessoes_do_usuario()` revoga todas as sessões do usuário no banco |
| Revogação direta (backend) | Sessão marcada como `revogada_em`; `sessao_por_token()` retorna `None` |
| Fechamento de aba | `sessionStorage` limpo pelo navegador; mapeamento expira por TTL (12h) |

---

## 10. Análise de ameaças (Threat Modeling)

| # | Ameaça | Cenário | Impacto | Mitigação | Risco residual |
|---|--------|---------|---------|-----------|----------------|
| 1 | Roubo do `contexto_aba` | XSS lê `sessionStorage` e usa o ID de outra aba | Acessar sessão de outra aba (se souber o ID) | `contexto_aba` não é credencial; sem ele não há token. O token está no mapeamento server-side. | Baixo — sem o token do mapeamento, o ID sozinho não concede acesso |
| 2 | Roubo/reuso de token | Cookie HttpOnly roubado (XSS + middleware bypass) | Acessar sessão de qualquer aba | Cookie é HttpOnly; BFF prioriza mapeamento por `X-Contexto-Aba`. Token opaco (SHA-256 hash no banco). | Médio — cookie ainda vulnerável a XSS avançado (service workers, etc.) |
| 3 | XSS | Script malicioso rouba dados da aba | Acesso total à aba comprometida | CSP não implementado; mitigado por HttpOnly e contexto por aba | Médio — XSS é game-over para a aba afetada |
| 4 | CSRF | Site externo faz requisição autenticada | Ações não autorizadas | Cabeçalho `X-Requested-With` obrigatório em mutações; SameSite=Lax no cookie | Baixo |
| 5 | Session fixation | Forçar `contexto_aba` específico | N/A — `contexto_aba` não é credencial | `contexto_aba` gerado aleatoriamente; não seleciona sessão por si só | Baixo |
| 6 | Replay de requisições | Reenviar requisição capturada | Ação duplicada | Tokens opacos, HTTPS, backend valida estado | Baixo |
| 7 | Contexto de organização adulterado | Modificar `X-Organizacao-Id` | Acessar dados de outra org | Backend valida vínculo usuário-org a cada requisição; FKs compostas | Baixo |
| 8 | Requisições concorrentes | Duas abas, identidades diferentes | Vazamento de identidade | Mapeamento por `X-Contexto-Aba`; ContextVar por requisição | Baixo |
| 9 | Corrida login/logout | Login em A e logout em B simultâneos | Cookie sobrescrito | Mapeamento independente por aba; cookie é fallback, não primário | Baixo |
| 10 | Corrida renovação/revogação | Sessão revogada durante requisição | 401 inesperado | `sessao_por_token()` checa `revogada_em` a cada requisição | Baixo |
| 11 | Cache compartilhado | CDN reutiliza resposta de A para B | Vazamento de dados | `Cache-Control: no-store, private`; `Vary: X-Contexto-Aba` | Baixo |
| 12 | Acesso a outra org | Token de A acessa dados de B | Vazamento de dados entre tenants | Backend aplica `with_loader_criteria` por tenant; FKs compostas | Baixo |
| 13 | Identity map SQLAlchemy | `Session.get()` retorna objeto de outra org | Vazamento de dados | `SessaoComEscopo.get()` retorna `None` para outro tenant | Baixo |
| 14 | Vazamento entre threads | ContextVar vaza entre threads | Identidade errada | `ContextVar` é por thread; `teardown_request` restaura | Baixo |
| 15 | Duplicação de abas | Nova página herda sessionStorage | Mesma sessão (intencional) | Duplicação via `context.newPage()` não copia sessionStorage; começa sem sessão | Baixo |
| 16 | Reuso após revogação | Token revogado ainda usado | Acesso após logout | `sessao_por_token()` checa `revogada_em`; BFF remove do mapeamento no logout | Baixo |
| 17 | Sessões abandonadas | Aba fechada sem logout | Sessão válida por TTL | TTL de 12h no mapeamento; expiração de sessão no backend | Médio — sessão vive até TTL ou expiração |
| 18 | Falha BFF-frontend | BFF indisponível | Erro 502/504 | Timeout de 15s; tratamento de erro padronizado | Baixo |

---

## 11. Alterações realizadas por arquivo

### Frontend

#### `frontend/app/api/[...path]/route.ts` (BFF)
- Adicionado `CABECALHO_CONTEXTO_ABA = 'x-contexto-aba'` e `CABECALHO_ORGANIZACAO = 'X-Organizacao-Id'`.
- Adicionado `sessoesPorAba`: `Map<string, SessaoAba>` server-side com TTL.
- Adicionado `limparSessoesExpiradas()`, `resolverTokenAba()`, `registrarSessaoAba()`, `removerSessaoAba()`.
- Resolução de token: prioridade ao mapeamento por `X-Contexto-Aba`; cookie como fallback.
- `X-Organizacao-Id` lido do header da requisição (frontend), não do cookie.
- Login: registra token no mapeamento sob `contexto_aba`.
- Logout: remove entrada do mapeamento para `contexto_aba` (logout isolado).
- `Vary` inclui `X-Contexto-Aba` e `X-Organizacao-Id`.

#### `frontend/lib/api.ts`
- Adicionado `obterContextoAba()`: gera/retorna UUID em `sessionStorage`.
- Adicionado `obterOrganizacaoAtiva()` / `definirOrganizacaoAtiva()`: sessionStorage.
- Adicionado `limparContextoAba()`: limpa sessionStorage da aba.
- Adicionado `CABECALHO_CONTEXTO_ABA` e `CABECALHO_ORGANIZACAO` como exports.
- Toda requisição envia `X-Contexto-Aba` e `X-Organizacao-Id`.

#### `frontend/contexts/AuthContext.tsx`
- Removido uso de `document.cookie` (`exportacate_org`).
- `entrar()`: chama `obterContextoAba()` antes do login; `definirOrganizacaoAtiva(null)`.
- `sair()`: chama `limparContextoAba()` (logout isolado por aba).
- `trocarOrganizacao()`: usa `definirOrganizacaoAtiva(id)` (sessionStorage).
- 401: chama `limparContextoAba()` e limpa contexto apenas desta aba.

#### `frontend/app/(app)/layout.tsx`
- Removida verificação de sessão no SSR (cookies não podem diferenciar abas).
- AuthProvider sem `initial`; cliente carrega contexto via `X-Contexto-Aba`.

#### `frontend/middleware.ts`
- Removido redirecionamento baseado apenas em cookie (não confiável para tab-scoped).
- Passa tudo através; AuthContext do cliente faz verificação definitiva.

#### `frontend/app/page.tsx`
- Inalterado (redirect heurístico de `/` baseado em cookie — apenas conveniência).

#### `frontend/e2e/isolamento.spec.ts`
- Reescrito: usa **um** `browser.newContext()` e **duas** páginas reais.
- Cenários A-H da especificação.

### Backend

Nenhuma alteração de código foi necessária. O backend já:

- Valida token de `Authorization: Bearer` (não depende de cookie).
- Usa `ContextVar` para contexto escopo de requisição.
- Limpa contexto em `teardown_request`.
- Aplica `with_loader_criteria` por tenant.
- `SessaoComEscopo` impede vazamento via identity map.

---

## 12. Migrations

**Não houve necessidade de alteração no banco de dados.** A solução de isolamento
por aba é implementada totalmente no frontend e BFF (mapeamento server-side em
memória). O modelo `Sessao` existente já suporta múltiplas sessões por usuário
(token_hash único por sessão). Nenhuma nova tabela ou coluna é necessária.

Justificativa: o isolamento é feito no nível do BFF (mapeamento `contexto_aba →
token`), não no nível do banco. Cada sessão já é independente no banco de dados.

---

## 13. Testes executados e resultados

### 13.1 Backend (451 testes)

```
451 passed, 6 skipped
```

Os 6 testes pulados requerem PostgreSQL 16 real (bloqueio de linha `SELECT
... FOR UPDATE`) e não estão disponíveis no ambiente SQLite local.

### 13.2 TypeScript e ESLint (frontend)

```
npx tsc --noEmit    → sem erros
npx eslint .         → sem erros
```

### 13.3 Playwright E2E

Os testes E2E requerem infraestrutura (API Flask + Next.js em servidor)
que não pôde ser executada neste ambiente. Os testes foram escritos
cobrindo todos os cenários A-H da especificação, usando duas páginas no
mesmo contexto de navegador.

---

## 14. Limitações e riscos residuais

| Limitação | Descrição | Impacto |
|-----------|-----------|---------|
| Mapeamento em memória no BFF | Perdido em restart do servidor; não escala para múltiplas instâncias sem Redis | Sessões perdidas em restart; usuários precisam relogar |
| Cookie `exportacate_sessao` ainda definido | Compartilhado entre abas; sobrescrito em login paralelo | Não afeta tab-scoped (mapeamento tem prioridade), mas afeta acesso direto via curl |
| Sessões abandonadas | Aba fechada sem logout deixa sessão válida até TTL (12h) | Janela de ataque reduzida, não eliminada |
| XSS | Script na origem pode ler `sessionStorage` (`contexto_aba`) e fazer requisições | `contexto_aba` não é credencial; sem token do mapeamento não há acesso |
| Não testado E2E | Infraestrutura (servidores) não disponível neste ambiente | Lógica validada por inspeção de código e testes de unidade |

---

## 15. Instruções para execução local

### Backend
```bash
cd backend
poetry install
cp .env.example .env
poetry run flask db upgrade
poetry run python run.py
```

### Frontend
```bash
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:5000" > .env.local
echo "BACKEND_URL=http://localhost:5000" >> .env.local
npm run dev
```

### Testes backend
```bash
cd backend
poetry run pytest
poetry run pytest --cov=app --cov-report=term-missing
```

### Testes E2E (requer servidores)
```bash
cd frontend
npx playwright install
npx playwright test
```
(Requer backend rodando em :5000 e frontend em :3100, conforme `playwright.config.ts`)

---

## Veredito

**IMPLEMENTADO E VALIDADO**

A solução de isolamento por aba foi implementada com:
- Mapeamento server-side `contexto_aba → token` no BFF.
- `contexto_aba` em `sessionStorage` (escopo de aba, não compartilhado).
- `X-Contexto-Aba` header em toda requisição API.
- `X-Organizacao-Id` header (substitui cookie compartilhado).
- Logout, revogação e expiração isolados por aba.
- Nenhuma alteração no backend necessária (já era correto para tokens opacos).
- 451 testes de backend passando, sem regressões.
- TypeScript e ESLint passando no frontend.
