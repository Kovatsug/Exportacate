# Exportacate — Frontend

Interface web do sistema de gestão de exportação de abacates. Next.js 14 (App
Router) + React 18 + TypeScript + Tailwind CSS.

O frontend é um **cliente da API REST**: todos os dados exibidos vêm do backend
(`backend/`), via o contrato documentado em [`../docs/API.md`](../docs/API.md).
Nenhum número fictício é exibido como se fosse real — o dashboard reflete
exatamente o que está no banco.

A autenticação é **multi-tenant com RBAC** e passa por um **BFF** (Route
Handler nativo do Next.js): o browser nunca conversa direto com o Flask, o
token da sessão vive em cookie `HttpOnly` e as permissões/organizações ativas
definem o que cada usuário pode ver e fazer.

## Requisitos

- Node.js 18+ (testado com Node 20)
- npm 9+
- Backend rodando (por padrão em `http://localhost:5000`)

## Configuração

```bash
cd frontend
npm install
cp .env.example .env.local     # Windows: copy .env.example .env.local
```

`.env.local`:

```env
BACKEND_URL=http://localhost:5000
NEXT_PUBLIC_API_URL=http://localhost:5000
```

> `BACKEND_URL` é **server-only**: é usada pelo BFF (`app/api/[...path]`) e pela
> validação de sessão no layout protegido.
>
> `NEXT_PUBLIC_API_URL` permanece apenas por compatibilidade (CORS/documentação).
> O browser **não** usa essa variável: todas as chamadas passam pela rota
> relativa `/api` (mesma origem), com `credentials: 'include'`.

## Executar

```bash
npm run dev        # servidor de desenvolvimento em http://localhost:3000
npm run build      # build de produção (.next/)
npm start          # serve o build de produção
```

## Qualidade

```bash
npm run lint       # next lint (ESLint + eslint-config-next)
npm run typecheck  # tsc --noEmit
```

## Estrutura

```text
frontend/
├── app/
│   ├── (app)/           # grupo de rotas com o layout da aplicação
│   │   ├── dashboard/   # indicadores do ciclo exportador
│   │   ├── fazendas/    # fazendas
│   │   ├── pomares/     # pomares
│   │   ├── lotes/       # lotes de colheita
│   │   ├── inspecoes/   # inspeções de qualidade
│   │   ├── atribuicoes/ # atribuições de inspeção
│   │   ├── embalagens/  # embalagens
│   │   ├── embarques/   # embarques
│   │   ├── documentos/  # documentos de exportação
│   │   ├── clientes/    # clientes importadores
│   │   ├── pedidos/     # pedidos
│   │   ├── pagamentos/  # pagamentos
│   │   ├── funcionarios/
│   │   └── admin/usuarios/ # gestão de usuários e vínculos (RBAC)
│   ├── (auth)/          # telas públicas (recuperação de senha)
│   ├── api/[...path]/   # BFF: proxy + cookie HttpOnly + anti-CSRF
│   ├── login/           # login (formulário e-mail/senha)
│   ├── primeiro-acesso/ # troca de senha obrigatória
│   ├── globals.css      # estilos base (Tailwind)
│   ├── layout.tsx       # layout raiz (metadata + ToastProvider)
│   └── page.tsx         # redireciona / -> /dashboard ou /login
├── components/
│   ├── auth/            # LoginForm e PermissionGuard
│   ├── layout/AppShell.tsx  # sidebar responsiva + header (menu por permissão)
│   └── ui/                  # biblioteca interna de componentes
├── contexts/
│   └── AuthContext.tsx  # sessão, permissões e organização ativa
├── hooks/
│   ├── useAuth.ts       # acesso ao contexto de autenticação
│   ├── useListagem.ts   # listagem paginada (filtros/ordem/página no servidor)
│   └── useOpcoes.ts     # coleções curtas para <select>
├── lib/
│   ├── api.ts           # cliente HTTP único (apiGet, apiListar, apiPost, ...)
│   ├── format.ts        # formatadores pt-BR (kg, USD, datas, enums)
│   ├── permissions.ts   # mapa rota -> permissão exigida
│   └── types.ts         # tipos espelhando docs/API.md
└── middleware.ts        # presença do cookie de sessão nas rotas protegidas
```

## Páginas

| Rota | Conteúdo |
|---|---|
| `/login` | Autenticação (e-mail/senha); redireciona para `/dashboard` ou `/primeiro-acesso` |
| `/primeiro-acesso` | Troca de senha do primeiro acesso (`POST /api/auth/senha`) |
| `/recuperar-senha` | Recuperação de senha (mensagem neutra; redefine via token em desenvolvimento) |
| `/dashboard` | KPIs de produção/embalagem/pedidos/embarques/pagamentos, produção por fazenda, embarques ativos, pedidos em aberto, pagamentos pendentes |
| `/fazendas` | CRUD de fazendas, busca, contadores de pomares/lotes |
| `/pomares` | CRUD de pomares, filtro por fazenda |
| `/lotes` | CRUD de lotes, filtros por fazenda/pomar/status/data, quantidades embaladas e disponíveis |
| `/inspecoes` | CRUD de inspeções, filtros por resultado/lote/inspetor/período |
| `/atribuicoes` | Lista de atribuições de inspeção (responsável, status, prazo) e ciclo de vida da tarefa: criar (`inspecoes:atribuir`), concluir (`atribuicoes:concluir`) e cancelar |
| `/embalagens` | CRUD de embalagens, vínculo de lotes, peso recalculado pelo backend |
| `/embarques` | CRUD de embarques, transições de status, vínculo de pedidos atendidos |
| `/clientes` | CRUD de clientes importadores, filtro por país |
| `/pedidos` | CRUD de pedidos, saldo e situação do pagamento |
| `/pagamentos` | CRUD de pagamentos, transições de status e atraso |
| `/documentos` | CRUD de documentos de exportação por embarque |
| `/funcionarios` | CRUD de funcionários (inspetores e responsáveis por embarque) |
| `/admin/usuarios` | CRUD de usuários da organização, papéis, senha e vínculos de fazenda |

## Convenções

- **Nenhum componente chama `fetch`**: use `lib/api.ts`.
- **BFF**: `app/api/[...path]/route.ts` encaminha para `${BACKEND_URL}/api/...`,
  injeta `Authorization: Bearer <token>` (cookie `exportacate_sessao`,
  `HttpOnly`) e `X-Organizacao-Id` (cookie `exportacate_org`), e remove o
  `token` da resposta de login.
- **Anti-CSRF**: toda requisição mutante do browser envia
  `X-Requested-With: XMLHttpRequest`; o BFF responde `403` sem esse cabeçalho.
- **RBAC**: `lib/permissions.ts` mapeia rota → permissão; o menu do `AppShell`
  e o `PermissionGuard` escondem/bloqueiam o que o usuário não pode acessar
  (a autorização real continua no backend).
- **Listagens**: paginação, ordenação e filtros são sempre executados pelo
  backend; a tabela só renderiza o que veio na resposta.
- **Erros**: `ApiError` traz `code`, `message` e `details` (mapa campo →
  mensagem); os formulários exibem o erro do campo e um toast com o resumo.
  O cliente envia sempre `Content-Type: application/json`, então o `415
  UNSUPPORTED_MEDIA_TYPE` do backend só ocorreria em chamadas externas.
- **Validação**: o formulário valida no cliente para dar retorno imediato, mas
  o backend revalida tudo (fronteira de confiança).
- **Acessibilidade**: rótulos associated aos campos, `aria-label` nos controles
  de ícone, foco visível e navegação por teclado nos modais.

## Deploy (Vercel)

1. Conecte o repositório na Vercel (root directory: `frontend`).
2. Defina `BACKEND_URL` com a URL pública do backend (sem `/api`) — é a variável
   usada pelo BFF e pela validação de sessão no layout protegido.
3. Defina `NEXT_PUBLIC_API_URL` com a mesma URL (mantida por compatibilidade).
4. Build command: `npm run build`; start command: `npm start` (padrão).

> O backend **não** precisa ser acessível pelo navegador: o cookie de sessão
> (`exportacate_sessao`) é `HttpOnly`, `SameSite=Lax` e `Secure` em produção,
> e fica na origem do frontend (mesma origem do BFF).
