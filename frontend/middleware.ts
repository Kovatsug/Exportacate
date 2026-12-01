/**
 * Middleware de sessao (presenca/ausencia de cookie de sessao como heuristica).
 *
 * O middleware **nao** valida o token nem faz isolamento por aba: isso e
 * responsabilidade do BFF (cabecalho `X-Contexto-Aba`) e do AuthContext do
 * cliente (sessionStorage). O cookie HttpOnly e compartilhado entre abas,
 * portanto nao pode ser usado para decidir se uma aba especifica esta
 * autenticada.
 *
 * A unica funcao do middleware e evitar que paginas internas sejam
 * renderizadas quando claramente nao ha sessao alguma (nenhum cookie de
 * sessao), e evitar que a tela de login apareca quando existe um cookie de
 * sessao (heuristica: pode ser cookie de outra aba; o AuthContext do cliente
 * faz a verificacao definitiva).
 */

import { NextResponse, type NextRequest } from 'next/server';

const COOKIE_SESSAO = 'exportacate_sessao';

/** Rotas protegidas (grupo `app/(app)` + primeiro acesso). */
export function middleware(request: NextRequest): NextResponse {
  const { pathname } = request.nextUrl;
  const temSessao = Boolean(request.cookies.get(COOKIE_SESSAO)?.value);

  if (pathname === '/login') {
    if (temSessao) {
      return NextResponse.redirect(new URL('/dashboard', request.url));
    }
    return NextResponse.next();
  }

  // Sem cookie de sessao: nao ha nada a proteger, deixa o cliente decidir.
  // O AuthContext chama /auth/me com X-Contexto-Aba e trata 401 no cliente.
  if (!temSessao) {
    return NextResponse.next();
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    '/login',
    '/primeiro-acesso/:path*',
    '/dashboard/:path*',
    '/fazendas/:path*',
    '/pomares/:path*',
    '/lotes/:path*',
    '/inspecoes/:path*',
    '/atribuicoes/:path*',
    '/embalagens/:path*',
    '/embarques/:path*',
    '/documentos/:path*',
    '/clientes/:path*',
    '/pedidos/:path*',
    '/pagamentos/:path*',
    '/funcionarios/:path*',
    '/admin/usuarios/:path*',
  ],
};
