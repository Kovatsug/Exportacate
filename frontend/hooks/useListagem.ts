'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { apiListar, mensagemDeErro, type QueryParams, type QueryValue } from '@/lib/api';
import { useAuth } from '@/hooks/useAuth';
import type { PageMeta } from '@/lib/types';

const META_VAZIO: PageMeta = { page: 1, per_page: 20, total: 0, total_pages: 0 };

/** Atrasa a propagacao de um valor (usado nos campos de busca textual). */
export function useDebounce<T>(valor: T, atraso = 350): T {
  const [atrasado, setAtrasado] = useState(valor);

  useEffect(() => {
    const timer = setTimeout(() => setAtrasado(valor), atraso);
    return () => clearTimeout(timer);
  }, [valor, atraso]);

  return atrasado;
}

export interface Listagem<T> {
  itens: T[];
  meta: PageMeta;
  carregando: boolean;
  erro: string | null;
  page: number;
  perPage: number;
  sort?: string;
  order: 'asc' | 'desc';
  filtros: QueryParams;
  recarregar: () => Promise<void>;
  irParaPagina: (page: number) => void;
  definirPerPage: (perPage: number) => void;
  definirOrdenacao: (chave: string) => void;
  definirFiltro: (chave: string, valor: QueryValue) => void;
  limparFiltros: () => void;
}

/**
 * Estado de listagem paginada (filtros + ordenacao + paginacao).
 *
 * Todos os parametros sao enviados ao backend, que aplica a whitelist de
 * ordenacao e a paginacao. Nenhum dado e filtrado no navegador.
 */
export function useListagem<T>(caminho: string, filtrosIniciais: QueryParams = {}): Listagem<T> {
  // A listagem e **por tenant**: quando a organizacao ativa muda, os
  // dados precisam ser recarregados — sem isso, a tela continuaria
  // exibindo os dados da organizacao anterior.
  const { organizacaoAtiva } = useAuth();
  const organizacaoId = organizacaoAtiva?.id ?? '';

  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(20);
  const [sort, setSort] = useState<string | undefined>(undefined);
  const [order, setOrder] = useState<'asc' | 'desc'>('asc');
  const [filtros, setFiltros] = useState<QueryParams>(() => ({ ...filtrosIniciais }));
  const [itens, setItens] = useState<T[]>([]);
  const [meta, setMeta] = useState<PageMeta>(META_VAZIO);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  const parametros = useMemo(
    () => ({ ...filtros, page, per_page: perPage, sort, order }),
    [filtros, page, perPage, sort, order],
  );

  const recarregar = useCallback(async () => {
    setCarregando(true);
    setErro(null);
    try {
      const resposta = await apiListar<T>(caminho, parametros);
      setItens(resposta.data);
      setMeta(resposta.meta);
    } catch (capturado) {
      setErro(mensagemDeErro(capturado));
      setItens([]);
      setMeta(META_VAZIO);
    } finally {
      setCarregando(false);
    }
  }, [caminho, parametros]);

  useEffect(() => {
    void recarregar();
  }, [recarregar, organizacaoId]);

  const irParaPagina = useCallback((novaPagina: number) => {
    setPage(Math.max(1, novaPagina));
  }, []);

  const definirPerPage = useCallback((novoPerPage: number) => {
    setPerPage(novoPerPage);
    setPage(1);
  }, []);

  const definirOrdenacao = useCallback(
    (chave: string) => {
      setSort((atual) => {
        if (atual === chave) {
          setOrder((ordemAtual) => (ordemAtual === 'asc' ? 'desc' : 'asc'));
          return atual;
        }
        setOrder('asc');
        return chave;
      });
      setPage(1);
    },
    [],
  );

  const definirFiltro = useCallback((chave: string, valor: QueryValue) => {
    setFiltros((atuais) => ({ ...atuais, [chave]: valor }));
    setPage(1);
  }, []);

  const limparFiltros = useCallback(() => {
    setFiltros({ ...filtrosIniciais });
    setPage(1);
    // `filtrosIniciais` e estavel por contrato (literal do chamador).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return {
    itens,
    meta,
    carregando,
    erro,
    page,
    perPage,
    sort,
    order,
    filtros,
    recarregar,
    irParaPagina,
    definirPerPage,
    definirOrdenacao,
    definirFiltro,
    limparFiltros,
  };
}
