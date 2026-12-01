'use client';

/**
 * Contexto de autenticacao e autorizacao (multi-tenant / RBAC).
 *
 * O token **nunca** chega ao JavaScript: ele vive em cookie `HttpOnly`
 * gerenciado pelo BFF (`app/api/[...path]/route.ts`). O contexto apenas
 * consome `GET /api/auth/me` e mantem o estado da sessao em memoria.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { usePathname, useRouter } from 'next/navigation';
import {
  ApiError,
  apiGet,
  apiPost,
  definirOrganizacaoAtiva,
  limparContextoAba,
  obterContextoAba,
  obterOrganizacaoAtiva,
} from '@/lib/api';
import type {
  ContextoSessao,
  OrganizacaoPlataforma,
  OrganizacaoResumo,
  UsuarioSessao,
} from '@/lib/types';

/** Rotas acessiveis sem sessao. */
const CAMINHOS_PUBLICOS = ['/login', '/recuperar-senha'];

export interface AuthContextValue {
  usuario: UsuarioSessao | null;
  organizacaoAtiva: OrganizacaoResumo | null;
  organizacoes: OrganizacaoResumo[];
  permissoes: string[];
  /** `null` = alcance total de fazendas. */
  fazendas: string[] | null;
  ehAdminPlataforma: boolean;
  carregando: boolean;
  autenticado: boolean;
  entrar: (email: string, senha: string) => Promise<ContextoSessao | null>;
  sair: () => Promise<void>;
  trocarOrganizacao: (id: string) => Promise<void>;
  pode: (permissao: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export interface AuthProviderProps {
  children: ReactNode;
  /**
   * Contexto obtido **no servidor** (layout protegido). Quando informado,
   * o provider ja comeca autenticado e nao repete a chamada a `/auth/me`.
   */
  initial?: ContextoSessao | null;
}

export function AuthProvider({ children, initial }: AuthProviderProps) {
  const router = useRouter();
  const pathname = usePathname();
  const pathnameRef = useRef(pathname);

  const [contexto, setContexto] = useState<ContextoSessao | null>(initial ?? null);
  const [organizacoesPlataforma, setOrganizacoesPlataforma] = useState<OrganizacaoResumo[]>([]);
  const [carregando, setCarregando] = useState(!initial);

  const temInicial = Boolean(initial);

  useEffect(() => {
    pathnameRef.current = pathname;
  }, [pathname]);

  /** Carrega (ou recarrega) o contexto de acesso da API. */
  const carregarContexto = useCallback(async (): Promise<ContextoSessao | null> => {
    try {
      const resposta = await apiGet<ContextoSessao>('/auth/me');
      setContexto(resposta.data);
      return resposta.data;
    } catch (erro) {
      // Somente o **401** encerra a sessao. Um 403 (permissao/tenant) ou
      // uma falha temporaria (5xx, rede) nao podem apagar o contexto: o
      // usuario perderia a tela e a aplicacao cairia em estado
      // inconsistente. Nestes casos o contexto atual e preservado.
      if (erro instanceof ApiError && erro.status === 401) {
        setContexto(null);
        limparContextoAba();
        if (!CAMINHOS_PUBLICOS.includes(pathnameRef.current)) {
          router.replace('/login');
        }
      }
      return null;
    } finally {
      setCarregando(false);
    }
  }, [router]);

  useEffect(() => {
    // Com o contexto do servidor nao ha necessidade de repetir a chamada.
    if (temInicial) {
      setCarregando(false);
      return;
    }
    void carregarContexto();
  }, [carregarContexto, temInicial]);

  /**
   * O administrador da plataforma pode atuar em qualquer organizacao:
   * carregamos o catalogo completo para o seletor de organizacao ativa.
   */
  useEffect(() => {
    if (!contexto?.eh_admin_plataforma) {
      setOrganizacoesPlataforma([]);
      return;
    }
    let cancelado = false;
    const carregar = async () => {
      try {
        const resposta = await apiGet<OrganizacaoPlataforma[]>('/organizacoes');
        if (cancelado) {
          return;
        }
        setOrganizacoesPlataforma(
          (resposta.data ?? []).map((organizacao) => ({
            id: organizacao.id,
            nome: organizacao.nome,
            slug: organizacao.slug,
          })),
        );
      } catch {
        // Sem permissao (ou backend indisponivel): mantem os vinculos do usuario.
        if (!cancelado) {
          setOrganizacoesPlataforma([]);
        }
      }
    };
    void carregar();
    return () => {
      cancelado = true;
    };
  }, [contexto?.eh_admin_plataforma]);

  /** Autentica o usuario (o BFF grava o cookie HttpOnly da sessao e
   *  registra o token no mapeamento server-side por contexto de aba). */
  const entrar = useCallback(
    async (email: string, senha: string): Promise<ContextoSessao | null> => {
      // Garante que esta aba tenha um contexto de aba antes de autenticar.
      obterContextoAba();
      // Remove qualquer cookie de organizacao deixado por outra aba:
      // cada aba escolhe a sua propria organizacao.
      definirOrganizacaoAtiva(null);
      await apiPost('/auth/login', { email: email.trim(), senha });
      // A organizacao ativa pode pertencer a outro usuario: recomeca o contexto.
      setCarregando(true);
      const contexto = await carregarContexto();
      if (!contexto) {
        // O login pode ter dado certo e a carga do contexto falhar
        // (rede/5xx): o formulario precisa avisar, em vez de navegar
        // para uma tela quebrada.
        throw new ApiError('Não foi possível carregar os dados da sessão. Tente novamente.', {
          code: 'SESSION_LOAD_FAILED',
        });
      }
      return contexto;
    },
    [carregarContexto],
  );

  /** Encerra a sessao apenas desta aba (logout isolado por aba). */
  const sair = useCallback(async (): Promise<void> => {
    try {
      await apiPost('/auth/logout');
    } catch {
      // Mesmo com falha no backend o mapeamento da aba e removido pelo BFF.
    }
    limparContextoAba();
    setContexto(null);
    setCarregando(false);
    router.replace('/login');
    router.refresh();
  }, [router]);

  /** Troca a organizacao ativa apenas desta aba (persistida em sessionStorage). */
  const trocarOrganizacao = useCallback(
    async (id: string): Promise<void> => {
      if (!id) {
        return;
      }
      definirOrganizacaoAtiva(id);
      setCarregando(true);
      await carregarContexto();
      router.refresh();
    },
    [carregarContexto, router],
  );

  /** Indica se o usuario possui a permissao informada. */
  const pode = useCallback(
    (permissao: string): boolean => {
      if (!contexto) {
        return false;
      }
      if (contexto.eh_admin_plataforma) {
        return true;
      }
      return contexto.permissoes.includes(permissao);
    },
    [contexto],
  );

  /** Organizacoes disponiveis para o seletor (vinculos + plataforma). */
  const organizacoes = useMemo<OrganizacaoResumo[]>(() => {
    const vinculos = contexto?.organizacoes ?? [];
    if (organizacoesPlataforma.length === 0) {
      return vinculos;
    }
    const mapa = new Map<string, OrganizacaoResumo>();
    vinculos.forEach((organizacao) => mapa.set(organizacao.id, organizacao));
    organizacoesPlataforma.forEach((organizacao) => {
      if (!mapa.has(organizacao.id)) {
        mapa.set(organizacao.id, organizacao);
      }
    });
    return Array.from(mapa.values());
  }, [contexto?.organizacoes, organizacoesPlataforma]);

  const valor = useMemo<AuthContextValue>(
    () => ({
      usuario: contexto?.usuario ?? null,
      organizacaoAtiva: contexto?.organizacao_ativa ?? null,
      organizacoes,
      permissoes: contexto?.permissoes ?? [],
      fazendas: contexto?.fazendas ?? null,
      ehAdminPlataforma: contexto?.eh_admin_plataforma ?? false,
      carregando,
      autenticado: Boolean(contexto?.usuario),
      entrar,
      sair,
      trocarOrganizacao,
      pode,
    }),
    [contexto, organizacoes, carregando, entrar, sair, trocarOrganizacao, pode],
  );

  return <AuthContext.Provider value={valor}>{children}</AuthContext.Provider>;
}

/** Acesso ao contexto de autenticacao. */
export function useAuth(): AuthContextValue {
  const contexto = useContext(AuthContext);
  if (!contexto) {
    throw new Error('useAuth precisa estar dentro de <AuthProvider>.');
  }
  return contexto;
}
