/**
 * Cliente HTTP centralizado da API Exportacate.
 *
 * Regra do projeto: **nenhum componente chama `fetch` diretamente**.
 * Use `apiGet`, `apiListar`, `apiPost`, `apiPut` e `apiDelete`.
 */

import type { ApiErrorPayload, ApiResponse, Paginated } from './types';

const RAW_API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:5000';
const BASE_URL = `${RAW_API_URL.replace(/\/+$/, '')}/api`;
const TIMEOUT_MS = 15_000;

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

function buildUrl(path: string, params?: QueryParams): string {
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

async function request<T>(
  method: string,
  path: string,
  options: { body?: unknown; params?: QueryParams } = {},
): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.params), {
      method,
      headers: {
        Accept: 'application/json',
        ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
      cache: 'no-store',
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
