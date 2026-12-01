/**
 * Mapa de rota -> permissao exigida (RBAC do frontend).
 *
 * A lista de permissoes vem do backend (`GET /api/auth/me`) e segue o
 * catalogo de `backend/app/auth/permissions.py`. O frontend **apenas**
 * esconde menus e bloqueia telas: a autorizacao definitiva continua no
 * backend.
 */

/** Permissao exigida para acessar cada rota da aplicacao. */
export const PERMISSAO_POR_ROTA: Record<string, string> = {
  '/dashboard': 'dashboard:ler',
  '/fazendas': 'fazendas:ler',
  '/pomares': 'pomares:ler',
  '/lotes': 'lotes:ler',
  '/inspecoes': 'inspecoes:ler',
  '/atribuicoes': 'atribuicoes:ler',
  '/embalagens': 'embalagens:ler',
  '/embarques': 'embarques:ler',
  '/documentos': 'documentos:ler',
  '/clientes': 'clientes:ler',
  '/pedidos': 'pedidos:ler',
  '/pagamentos': 'pagamentos:ler',
  '/funcionarios': 'funcionarios:ler',
  '/admin/usuarios': 'usuarios:ler',
};

/** Rotas conhecidas que **nao** exigem permissao adicional. */
export const ROTAS_SEM_PERMISSAO: string[] = ['/login', '/recuperar-senha', '/primeiro-acesso'];

/** Normaliza um caminho (sem query string, sem barra final). */
function normalizar(caminho: string): string {
  const semQuery = caminho.split('?')[0].split('#')[0];
  const comBarra = semQuery.startsWith('/') ? semQuery : `/${semQuery}`;
  if (comBarra.length > 1 && comBarra.endsWith('/')) {
    return comBarra.slice(0, -1);
  }
  return comBarra;
}

/**
 * Permissao exigida pela rota informada.
 *
 * Usa o prefixo mais especifico (ex.: `/admin/usuarios` vence `/admin`).
 * Devolve `null` quando a rota nao exige permissao.
 */
export function permissaoDaRota(href: string): string | null {
  const caminho = normalizar(href);
  if (!caminho || caminho === '/') {
    return null;
  }

  let melhorRota = '';
  let melhorPermissao: string | null = null;
  for (const [rota, permissao] of Object.entries(PERMISSAO_POR_ROTA)) {
    const rotaNormalizada = normalizar(rota);
    const corresponde =
      caminho === rotaNormalizada || caminho.startsWith(`${rotaNormalizada}/`);
    if (!corresponde) {
      continue;
    }
    if (rotaNormalizada.length > melhorRota.length) {
      melhorRota = rotaNormalizada;
      melhorPermissao = permissao;
    }
  }

  return melhorPermissao;
}

/**
 * Indica se o usuario com as permissoes informedas pode acessar a rota.
 *
 * Rotas sem permissao mapped sao liberadas; a permissao `*` libera tudo.
 */
export function podeAcessar(permissoes: string[], href: string): boolean {
  const permissao = permissaoDaRota(href);
  if (!permissao) {
    return true;
  }
  if (permissoes.includes('*')) {
    return true;
  }
  return permissoes.includes(permissao);
}
