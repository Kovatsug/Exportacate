/**
 * Cliente HTTP centralizado da API Exportacate.
 *
 * Regra do projeto: **nenhum componente chama `fetch` diretamente**.
 * Use `apiGet`, `apiListar`, `apiPost`, `apiPut` e `apiDelete`.
 *
 * O browser conversa **apenas** com o BFF (`/api`, mesma origem): o token da
 * sessao vive em cookie `HttpOnly` (gerenciado pelo BFF) e o contexto de aba
 * (`contexto_aba` e `organizacaoAtiva`) vive em `sessionStorage` (escopo de
 * aba, nunca compartilhado entre abas do mesmo perfil).
 */

import type { ApiErrorPayload, ApiResponse, Paginated } from './types';

/** Base relativa: as chamadas do browser passam pelo Route Handler do BFF. */
const BASE_URL = '/api';
const TIMEOUT_MS = 15_000;

/** Chaves de sessionStorage (escopo de aba: so sobrevive a essa aba). */
const CONTEXTO_ABA_KEY = 'exportacate_contexto_aba';
const ORGANIZACAO_ATIVA_KEY = 'exportacate_org_ativa';

/** Metodos mutantes exigem o cabecalho anti-CSRF no BFF. */
export const CABECALHO_CSRF = 'X-Requested-With';
export const VALOR_CSRF = 'XMLHttpRequest';

/** Cabecalhos de isolamento por aba (enviados em toda requisicao). */
export const CABECALHO_CONTEXTO_ABA = 'X-Contexto-Aba';
export const CABECALHO_ORGANIZACAO = 'X-Organizacao-Id';

const METODOS_MUTANTES = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

export type QueryValue = string | number | boolean | undefined | null;
export type QueryParams = Record<string, QueryValue>;

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details?: Record<string, string>;

  constructor(
    message: string,
    options: { code?: string; status?: number; details?: Record<string, string> } = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = options.code ?? 'UNKNOWN_ERROR';
    this.status = options.status ?? 0;
    this.details = options.details;
  }
}

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }
  return `${BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
}

export function buildUrl(path: string, params?: QueryParams): string {
  const base = apiUrl(path);
  if (!params) {
    return base;
  }
  const search = new URLSearchParams();
  Object.entries(params).forEach(([chave, valor]) => {
    if (valor === undefined || valor === null || valor === '') {
      return;
    }
    search.append(chave, String(valor));
  });
  const query = search.toString();
  if (!query) {
    return base;
  }
  return `${base}${base.includes('?') ? '&' : '?'}${query}`;
}

/**
 * Identificador publico do contexto de autenticacao da aba corrente.
 *
 * E gerado aleatoriamente na primeira requisicao da aba e persistido em
 * `sessionStorage`, de modo que:
 * - sobrevive a refresh (F5) da mesma aba;
 * - nao e compartilhado com outras abas do mesmo perfil;
 * - e limpo quando a aba e fechada.
 *
 * Nao e uma credencial: apenas seleciona qual sessao o BFF deve usar
 * para esta aba. O segredo de autenticacao continua sendo o token
 * opaco (cookie HttpOnly / mapeamento server-side).
 */
export function obterContextoAba(): string {
  if (typeof sessionStorage === 'undefined') {
    return '';
  }
  let contexto = sessionStorage.getItem(CONTEXTO_ABA_KEY);
  if (!contexto) {
    contexto = crypto.randomUUID();
    sessionStorage.setItem(CONTEXTO_ABA_KEY, contexto);
  }
  return contexto;
}

/** Id da organizacao ativa da aba corrente (sessionStorage). */
export function obterOrganizacaoAtiva(): string | null {
  if (typeof sessionStorage === 'undefined') {
    return null;
  }
  return sessionStorage.getItem(ORGANIZACAO_ATIVA_KEY);
}

/** Define a organizacao ativa da aba corrente (sessionStorage). */
export function definirOrganizacaoAtiva(id: string | null): void {
  if (typeof sessionStorage === 'undefined') {
    return;
  }
  if (id) {
    sessionStorage.setItem(ORGANIZACAO_ATIVA_KEY, id);
  } else {
    sessionStorage.removeItem(ORGANIZACAO_ATIVA_KEY);
  }
}

/** Limpa o contexto de autenticacao da aba corrente (logout da aba). */
export function limparContextoAba(): void {
  if (typeof sessionStorage === 'undefined') {
    return;
  }
  sessionStorage.removeItem(CONTEXTO_ABA_KEY);
  sessionStorage.removeItem(ORGANIZACAO_ATIVA_KEY);
}

async function request<T>(
  method: string,
  path: string,
  options: { body?: unknown; params?: QueryParams } = {},
): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const mutante = METODOS_MUTANTES.has(method.toUpperCase());

  // Contexto de aba: cabecalho publico que permite ao BFF selecionar o
  // token de sessao correto para esta aba (isolamento multiusuario).
  const contextoAba = obterContextoAba();
  const organizacaoAtiva = obterOrganizacaoAtiva();

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.params), {
      method,
      headers: {
        Accept: 'application/json',
        ...(contextoAba ? { [CABECALHO_CONTEXTO_ABA]: contextoAba } : {}),
        ...(organizacaoAtiva ? { [CABECALHO_ORGANIZACAO]: organizacaoAtiva } : {}),
        ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(mutante ? { [CABECALHO_CSRF]: VALOR_CSRF } : {}),
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
      cache: 'no-store',
      credentials: 'include',
    });
  } catch (erro) {
    if (erro instanceof DOMException && erro.name === 'AbortError') {
      throw new ApiError('Tempo de resposta da API excedido. Tente novamente.', {
        code: 'TIMEOUT',
      });
    }
    throw new ApiError(
      'Não foi possível conectar à API. Verifique se o backend está em execução.',
      { code: 'NETWORK_ERROR' },
    );
  } finally {
    clearTimeout(timeout);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const texto = await response.text();
  let payload: unknown = null;
  if (texto) {
    try {
      payload = JSON.parse(texto);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const erro = (payload as ApiErrorPayload | null)?.error;
    throw new ApiError(erro?.message ?? `Erro ${response.status} ao chamar a API.`, {
      code: erro?.code ?? 'HTTP_ERROR',
      status: response.status,
      details: erro?.details,
    });
  }

  return payload as T;
}

/** Recurso unico (`{ data: ... }`). */
export async function apiGet<T>(path: string, params?: QueryParams): Promise<ApiResponse<T>> {
  return request<ApiResponse<T>>('GET', path, { params });
}

/** Colecao paginada (`{ data: [...], meta: {...} }`). */
export async function apiListar<T>(path: string, params?: QueryParams): Promise<Paginated<T>> {
  const resposta = await request<Paginated<T>>('GET', path, { params });
  return {
    data: resposta?.data ?? [],
    meta: resposta?.meta ?? { page: 1, per_page: 20, total: 0, total_pages: 0 },
  };
}

export async function apiPost<T>(path: string, body?: unknown): Promise<ApiResponse<T>> {
  return request<ApiResponse<T>>('POST', path, { body: body ?? {} });
}

export async function apiPut<T>(path: string, body?: unknown): Promise<ApiResponse<T>> {
  return request<ApiResponse<T>>('PUT', path, { body: body ?? {} });
}

export async function apiDelete<T = void>(path: string): Promise<T> {
  return request<T>('DELETE', path);
}

/** Mensagem amigavel para qualquer erro capturado nas paginas. */
export function mensagemDeErro(erro: unknown): string {
  if (erro instanceof ApiError) {
    return erro.message;
  }
  if (erro instanceof Error) {
    return erro.message;
  }
  return 'Ocorreu um erro inesperado.';
}
