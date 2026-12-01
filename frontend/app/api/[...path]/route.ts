/**
 * BFF (Backend-for-Frontend) do Exportacate.
 *
 * O browser **nunca** fala diretamente com o backend Flask:
 *
 * - a sessao de cada aba e mantida pelo BFF em um mapeamento
 *   server-side `contexto_aba -> token` (chaveado pelo cabeçalho
 *   `X-Contexto-Aba`, que vem do `sessionStorage` da aba);
 * - o cookie `exportacate_sessao` (HttpOnly) ainda e definido para
 *   acesso direto a API (curl/Swagger), mas **nao** e usado para
 *   resolver a sessao de requisicoes que trazem `X-Contexto-Aba`;
 * - a organizacao ativa e enviada pelo frontend no cabeçalho
 *   `X-Organizacao-Id` (vem do `sessionStorage` da aba), nao lida de
 *   um cookie compartilhado;
 * - toda requisicao mutante precisa do cabecalho `X-Requested-With`
 *   (anti-CSRF) e e rejeitada com 403 quando ele falta;
 * - o token e a senha nunca sao logados.
 */

import { NextResponse, type NextRequest } from 'next/server';

/** URL do backend (somente servidor). */
const BACKEND_URL = (
  process.env.BACKEND_URL ?? process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:5000'
).replace(/\/+$/, '');

/** Cookie HttpOnly com o token da sessao (acesso direto a API). */
const COOKIE_SESSAO = 'exportacate_sessao';
/** Cookie legivel com o id da organizacao ativa (retrocompatibilidade). */
const COOKIE_ORGANIZACAO = 'exportacate_org';
/** Duracao da sessao: 12 horas. */
const DURACAO_SESSAO_SEGUNDOS = 60 * 60 * 12;

/** Cabecalho que transporta o identificador publico de contexto de aba. */
const CABECALHO_CONTEXTO_ABA = 'x-contexto-aba';
/** Cabecalho anti-CSRF. */
const CABECALHO_CSRF = 'x-requested-with';
const VALOR_CSRF = 'XMLHttpRequest';
/** Cabecalho que transporta o id da organizacao ativa da aba. */
const CABECALHO_ORGANIZACAO = 'X-Organizacao-Id';

const METODOS_MUTANTES = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

/** Status HTTP que **nao** podem ter corpo (ex.: 204). */
const STATUS_SEM_CORPO = new Set([101, 204, 205, 304]);

/**
 * Cabecalhos de anti-cache.
 *
 * As respostas do BFF dependem do cookie de sessao **e** do cookie de
 * organizacao: sem `no-store` (e sem `Vary: Cookie`), um cache
 * intermediario (CDN, proxy) poderia entregar a resposta de um usuario
 * (ou de um tenant) para outro.
 */
const CABECALHOS_SEM_CACHE: Record<string, string> = {
  'Cache-Control': 'no-store, no-cache, must-revalidate, private',
  Pragma: 'no-cache',
  Expires: '0',
  // `X-Contexto-Aba` e relevante para a cache: respostas de abas com
  // sessoes diferentes nao podem ser reutilizadas entre si.
  Vary: 'Cookie, Authorization, X-Contexto-Aba, X-Organizacao-Id',
};

/** Limite do corpo encaminhado ao backend (1 MiB). */
const LIMITE_CORPO_BYTES = 1024 * 1024;

/** Tempo maximo de espera do backend (15 s). */
const TIMEOUT_BACKEND_MS = 15_000;

/** Codigo devolvido pelo backend quando o cookie de organizacao nao vale. */
const CODIGO_ORGANIZACAO_INVALIDA = 'ORGANIZACAO_NAO_ACESSIVEL';

/**
 * Sessao de uma aba especifica.
 *
 * O token e o segredo de autenticacao (opaco, vindo do backend). O
 * `contexto_aba` e um identificador publico gerado pelo frontend e
 * armazenado em `sessionStorage` — e portanto escopo de aba. Nao e uma
 * credencial: nao concede acesso por si so, apenas seleciona qual sessao
 * o BFF deve usar para aquela aba.
 */
interface SessaoAba {
  token: string;
  expiraEm: number; // epoch em milissegundos
}

/**
 * Mapeamento server-side de contexto de aba para sessao.
 *
 * Cada entrada associa um `contexto_aba` (publico, do sessionStorage da
 * aba) ao token de sessao desse mesmo tab. Como o cookie HttpOnly e
 * compartilhado entre abas, este mapa e a fonte da verdade para
 * requisicoes que trazem `X-Contexto-Aba`.
 *
 * Em producao com varias instancias este mapa deveria viver no Redis;
 * para o monolitho de unica instancia (e desenvolvimento) um Map em
 * memoria e suficiente.
 */
const sessoesPorAba = new Map<string, SessaoAba>();

/** TTL de uma entrada do mapa (12 horas, igual a duracao da sessao). */
const TTL_SESSAO_ABA_MS = DURACAO_SESSAO_SEGUNDOS * 1000;

/** Limpa entradas expiradas do mapa (chamado em cada requisicao). */
function limparSessoesExpiradas(): void {
  const agora = Date.now();
  sessoesPorAba.forEach((sessao, contexto) => {
    if (sessao.expiraEm <= agora) {
      sessoesPorAba.delete(contexto);
    }
  });
}

/**
 * Resolve o token da sessao para a aba indicada pelo `X-Contexto-Aba`.
 *
 * Devolve `undefined` quando nao ha sessao para aquele contexto (aba
 * nao autenticada ou sessao expirada/revogada).
 */
function resolverTokenAba(contextoAba: string | null): string | undefined {
  if (!contextoAba) {
    return undefined;
  }
  limparSessoesExpiradas();
  const sessao = sessoesPorAba.get(contextoAba);
  if (!sessao || sessao.expiraEm <= Date.now()) {
    sessoesPorAba.delete(contextoAba);
    return undefined;
  }
  return sessao.token;
}

/**
 * Registra (ou substitui) o token de sessao de um contexto de aba.
 */
function registrarSessaoAba(contextoAba: string, token: string): void {
  sessoesPorAba.set(contextoAba, {
    token,
    expiraEm: Date.now() + TTL_SESSAO_ABA_MS,
  });
}

/**
 * Remove a sessao de um contexto de aba (logout dessa aba so).
 */
function removerSessaoAba(contextoAba: string | null): void {
  if (contextoAba) {
    sessoesPorAba.delete(contextoAba);
  }
}

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

type ContextoRota = { params: { path: string[] } };

function ehObjeto(valor: unknown): valor is Record<string, unknown> {
  return typeof valor === 'object' && valor !== null && !Array.isArray(valor);
}

function respostaErro(
  status: number,
  code: string,
  message: string,
): NextResponse {
  return NextResponse.json(
    { error: { code, message } },
    { status, headers: CABECALHOS_SEM_CACHE },
  );
}

/** Codigo de erro do envelope `{ error: { code, message } }`. */
function codigoDoErro(payload: unknown): string | undefined {
  if (ehObjeto(payload) && ehObjeto(payload.error) && typeof payload.error.code === 'string') {
    return payload.error.code;
  }
  return undefined;
}

/** Resultado de uma chamada ao backend. */
interface ResultadoBackend {
  resposta: Response;
  texto: string;
  payload: unknown;
}

/**
 * Chama o backend com um tempo maximo de espera.
 *
 * Devolve `{ erro }` quando a chamada falha (timeout ou backend fora do
 * ar) — nesses casos a resposta ao browser e um 502/504 padronizado.
 */
async function consultarBackend(
  url: URL,
  metodo: string,
  headers: Headers,
  corpo: string | undefined,
): Promise<ResultadoBackend | { erro: NextResponse }> {
  const controlador = new AbortController();
  const temporizador = setTimeout(() => controlador.abort(), TIMEOUT_BACKEND_MS);
  let resposta: Response;
  try {
    resposta = await fetch(url, {
      method: metodo,
      headers,
      body: corpo,
      cache: 'no-store',
      signal: controlador.signal,
    });
  } catch (erro) {
    if (erro instanceof DOMException && erro.name === 'AbortError') {
      return {
        erro: respostaErro(
          504,
          'GATEWAY_TIMEOUT',
          'O servidor da API demorou demais para responder. Tente novamente.',
        ),
      };
    }
    return {
      erro: respostaErro(
        502,
        'BACKEND_UNAVAILABLE',
        'Nao foi possivel conectar ao servidor da API. Tente novamente em instantes.',
      ),
    };
  } finally {
    clearTimeout(temporizador);
  }

  const texto = await resposta.text();
  let payload: unknown = null;
  if (texto) {
    try {
      payload = JSON.parse(texto);
    } catch {
      payload = null;
    }
  }
  return { resposta, texto, payload };
}

async function encaminhar(
  request: NextRequest,
  metodo: string,
  params: { path: string[] },
): Promise<NextResponse> {
  // ------------------------------------------------------------------
  // Anti-CSRF: mutacoes exigem o cabecalho enviado pelo cliente HTTP.
  // ------------------------------------------------------------------
  if (METODOS_MUTANTES.has(metodo)) {
    if (request.headers.get(CABECALHO_CSRF) !== VALOR_CSRF) {
      return respostaErro(
        403,
        'CSRF_CHECK_FAILED',
        'Requisicao bloqueada: cabecalho X-Requested-With ausente ou invalido.',
      );
    }
  }

  const segmentos = Array.isArray(params.path) ? params.path : [];
  const caminho = segmentos.join('/');

  // ------------------------------------------------------------------
  // Guarda de path traversal: o BFF so encaminha para `/api/...` do
  // backend. Sem esta checagem, `..` normalizado pelo `new URL()` poderia
  // escapar de `/api` (e receber o cabecalho `Authorization`).
  // ------------------------------------------------------------------
  if (caminho === '' || caminho.includes('..')) {
    return respostaErro(400, 'INVALID_PATH', 'Caminho de recurso invalido.');
  }
  if (segmentos.some((segmento) => segmento === '' || segmento === '.' || segmento === '..')) {
    return respostaErro(400, 'INVALID_PATH', 'Caminho de recurso invalido.');
  }
  if (caminho.includes('%2f') || caminho.includes('%5c') || caminho.includes('\\')) {
    return respostaErro(400, 'INVALID_PATH', 'Caminho de recurso invalido.');
  }

  const url = new URL(`${BACKEND_URL}/api/${caminho}`);
  if (!url.pathname.startsWith(`${new URL(BACKEND_URL).pathname.replace(/\/$/, '')}/api/`)) {
    return respostaErro(400, 'INVALID_PATH', 'Caminho de recurso invalido.');
  }
  url.search = request.nextUrl.search;

  // ------------------------------------------------------------------
  // Cabecalhos repassados ao backend.
  // ------------------------------------------------------------------
  const headers = new Headers();
  const contentType = request.headers.get('content-type');
  const accept = request.headers.get('accept');
  if (contentType) {
    headers.set('Content-Type', contentType);
  }
  headers.set('Accept', accept ?? 'application/json');

  // Contexto de aba: identificador publico do sessionStorage da aba.
  // Usado para selecionar o token de sessao correto (isolamento por aba).
  const contextoAba = request.headers.get(CABECALHO_CONTEXTO_ABA);
  const contextoAbaLower = contextoAba ? contextoAba.toLowerCase() : null;

  // Resolucao do token: prioridade ao mapeamento server-side por contexto
  // de aba. O cookie HttpOnly e ignorado quando existe X-Contexto-Aba,
  // porque e compartilhado entre abas e nao pode diferenciar identidades.
  let tokenEnviado: string | undefined;
  if (contextoAbaLower) {
    tokenEnviado = resolverTokenAba(contextoAbaLower);
  }
  if (!tokenEnviado) {
    // Fallback para acesso direto a API (curl/Swagger) via cookie.
    const tokenCookie = request.cookies.get(COOKIE_SESSAO)?.value;
    if (tokenCookie) {
      tokenEnviado = tokenCookie;
    }
  }
  if (tokenEnviado) {
    headers.set('Authorization', `Bearer ${tokenEnviado}`);
  }

  // Organizacao ativa: lida do cabeçalho enviado pelo frontend (que le do
  // sessionStorage da aba), nunca do cookie compartilhado.
  const organizacaoId = request.headers.get(CABECALHO_ORGANIZACAO);
  if (organizacaoId) {
    headers.set(CABECALHO_ORGANIZACAO, organizacaoId);
  }

  // Corpo (JSON) repassado como recebido (com limite de tamanho).
  let corpo: string | undefined;
  if (metodo !== 'GET' && metodo !== 'HEAD') {
    const tamanhoDeclarado = Number(request.headers.get('content-length') ?? '0');
    if (Number.isFinite(tamanhoDeclarado) && tamanhoDeclarado > LIMITE_CORPO_BYTES) {
      return respostaErro(
        413,
        'PAYLOAD_TOO_LARGE',
        'Corpo da requisicao excede o limite permitido.',
      );
    }
    const texto = await request.text();
    if (new TextEncoder().encode(texto).length > LIMITE_CORPO_BYTES) {
      return respostaErro(
        413,
        'PAYLOAD_TOO_LARGE',
        'Corpo da requisicao excede o limite permitido.',
      );
    }
    corpo = texto.length > 0 ? texto : undefined;
  }

  // ------------------------------------------------------------------
  // Chamada ao backend.
  // ------------------------------------------------------------------
  let organizacaoInvalida = false;
  const primeira = await consultarBackend(url, metodo, headers, corpo);
  if ('erro' in primeira) {
    return primeira.erro;
  }

  let resultado = primeira;
  // O cookie de organizacao pode ter ficado obsoleto (o usuario perdeu o
  // vinculo com aquele tenant). Nesse caso o BFF **limpa** o cookie e
  // repete a chamada sem o cabecalho de organizacao — a API resolve a
  // organizacao padrao do usuario. A repeticao e segura: o 403 e
  // devolvido no `before_request`, antes de qualquer escrita.
  if (
    primeira.resposta.status === 403 &&
    headers.has(CABECALHO_ORGANIZACAO) &&
    codigoDoErro(primeira.payload) === CODIGO_ORGANIZACAO_INVALIDA
  ) {
    headers.delete(CABECALHO_ORGANIZACAO);
    organizacaoInvalida = true;
    const segunda = await consultarBackend(url, metodo, headers, corpo);
    if ('erro' in segunda) {
      return segunda.erro;
    }
    resultado = segunda;
  }

  const { resposta: respostaBackend, texto, payload } = resultado;

  const ehLogin = metodo === 'POST' && caminho === 'auth/login';
  const ehLogout = metodo === 'POST' && caminho === 'auth/logout';

  let corpoSaida = texto;
  let tokenLogin: string | undefined;

  if (ehLogin && ehObjeto(payload) && ehObjeto(payload.data)) {
    const dados = payload.data;
    if (typeof dados.token === 'string' && dados.token.length > 0) {
      tokenLogin = dados.token;
      // O token passa a viver **apenas** no cookie HttpOnly.
      delete dados.token;
      corpoSaida = JSON.stringify(payload);
      // Registra o token no mapeamento server-side por contexto de aba,
      // para que esta aba use o seu proprio token (nao o do cookie,
      // compartilhado entre abas).
      if (contextoAbaLower) {
        registrarSessaoAba(contextoAbaLower, tokenLogin);
      }
    }
  }

  const contentTypeResposta =
    respostaBackend.headers.get('content-type') ?? 'application/json; charset=utf-8';
  const resposta = new NextResponse(
    STATUS_SEM_CORPO.has(respostaBackend.status) ? null : corpoSaida,
    {
      status: respostaBackend.status,
      headers: {
        ...CABECALHOS_SEM_CACHE,
        ...(STATUS_SEM_CORPO.has(respostaBackend.status)
          ? {}
          : { 'Content-Type': contentTypeResposta }),
      },
    },
  );

  if (organizacaoInvalida) {
    // O cookie de organizacao nao vale mais: remove-o do navegador.
    resposta.cookies.set(COOKIE_ORGANIZACAO, '', { path: '/', maxAge: 0 });
  }

  if (tokenLogin) {
    resposta.cookies.set(COOKIE_SESSAO, tokenLogin, {
      httpOnly: true,
      sameSite: 'lax',
      secure: process.env.NODE_ENV === 'production',
      path: '/',
      maxAge: DURACAO_SESSAO_SEGUNDOS,
    });
    // A organizacao ativa pode ter cambiado de usuario: recomeca.
    resposta.cookies.set(COOKIE_ORGANIZACAO, '', { path: '/', maxAge: 0 });
  }

  if (ehLogout) {
    // Revoga a sessao apenas deste contexto de aba (logout isolado por aba).
    removerSessaoAba(contextoAbaLower);
    resposta.cookies.set(COOKIE_SESSAO, '', {
      httpOnly: true,
      sameSite: 'lax',
      secure: process.env.NODE_ENV === 'production',
      path: '/',
      maxAge: 0,
    });
    resposta.cookies.set(COOKIE_ORGANIZACAO, '', { path: '/', maxAge: 0 });
  }

  return resposta;
}

export async function GET(request: NextRequest, contexto: ContextoRota): Promise<NextResponse> {
  return encaminhar(request, 'GET', contexto.params);
}

export async function POST(request: NextRequest, contexto: ContextoRota): Promise<NextResponse> {
  return encaminhar(request, 'POST', contexto.params);
}

export async function PUT(request: NextRequest, contexto: ContextoRota): Promise<NextResponse> {
  return encaminhar(request, 'PUT', contexto.params);
}

export async function DELETE(request: NextRequest, contexto: ContextoRota): Promise<NextResponse> {
  return encaminhar(request, 'DELETE', contexto.params);
}

export async function PATCH(request: NextRequest, contexto: ContextoRota): Promise<NextResponse> {
  return encaminhar(request, 'PATCH', contexto.params);
}
