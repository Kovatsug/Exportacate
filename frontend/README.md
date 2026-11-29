# Exportacate — Frontend

Interface web do sistema de gestão de exportação de abacates. Next.js 14 (App
Router) + React 18 + TypeScript + Tailwind CSS.

O frontend é um **cliente da API REST**: todos os dados exibidos vêm do backend
(`backend/`), via o contrato documentado em [`../docs/API.md`](../docs/API.md).
Nenhum número fictício é exibido como se fosse real — o dashboard reflete
exatamente o que está no banco.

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
NEXT_PUBLIC_API_URL=http://localhost:5000
```

> `NEXT_PUBLIC_*` é embutido no bundle do navegador: a variável aponta para a
> URL **pública** da API, sem barra final (`/api` é adicionado automaticamente).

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
│   │   ├── embalagens/  # embalagens
│   │   ├── embarques/   # embarques
│   │   ├── documentos/  # documentos de exportação
│   │   ├── clientes/    # clientes importadores
│   │   ├── pedidos/     # pedidos
│   │   ├── pagamentos/  # pagamentos
│   │   └── funcionarios/
│   ├── globals.css      # estilos base (Tailwind)
│   ├── layout.tsx       # layout raiz (metadata + ToastProvider)
│   └── page.tsx         # redireciona / -> /dashboard
├── components/
│   ├── layout/AppShell.tsx  # sidebar responsiva + header
│   └── ui/                  # biblioteca interna de componentes
├── hooks/
│   ├── useListagem.ts   # listagem paginada (filtros/ordem/página no servidor)
│   └── useOpcoes.ts     # coleções curtas para <select>
└── lib/
    ├── api.ts           # cliente HTTP único (apiGet, apiListar, apiPost, ...)
    ├── format.ts        # formatadores pt-BR (kg, USD, datas, enums)
    └── types.ts         # tipos espelhando docs/API.md
```

## Páginas

| Rota | Conteúdo |
|---|---|
| `/dashboard` | KPIs de produção/embalagem/pedidos/embarques/pagamentos, produção por fazenda, embarques ativos, pedidos em aberto, pagamentos pendentes |
| `/fazendas` | CRUD de fazendas, busca, contadores de pomares/lotes |
| `/pomares` | CRUD de pomares, filtro por fazenda |
| `/lotes` | CRUD de lotes, filtros por fazenda/pomar/status/data, quantidades embaladas e disponíveis |
| `/inspecoes` | CRUD de inspeções, filtros por resultado/lote/inspetor/período |
| `/embalagens` | CRUD de embalagens, vínculo de lotes, peso recalculado pelo backend |
| `/embarques` | CRUD de embarques, transições de status, vínculo de pedidos atendidos |
| `/clientes` | CRUD de clientes importadores, filtro por país |
| `/pedidos` | CRUD de pedidos, saldo e situação do pagamento |
| `/pagamentos` | CRUD de pagamentos, transições de status e atraso |
| `/documentos` | CRUD de documentos de exportação por embarque |
| `/funcionarios` | CRUD de funcionários (inspetores e responsáveis por embarque) |

## Convenções

- **Nenhum componente chama `fetch`**: use `lib/api.ts`.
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
2. Defina `NEXT_PUBLIC_API_URL` com a URL pública do backend (sem `/api`).
3. Build command: `npm run build`; start command: `npm start` (padrão).
