'use client';

import { useCallback, useEffect, useState } from 'react';
import { apiListar, mensagemDeErro, type QueryParams } from '@/lib/api';

/** Limite de itens carregados para os `<select>` (evita respostas gigantes). */
const LIMITE_ITENS = 500;
const TAMANHO_PAGINA = 100;

/**
 * Carrega uma colecao curta para preencher `<select>`.
 *
 * A API pagina no maximo 100 itens por pagina, entao as paginas sao percorridas
 * em sequencia (ate o limite) para que nenhum registro fique inacessivel no
 * formulario. Nao substitui a listagem paginada das telas.
 */
export function useOpcoes<T>(
  caminho: string,
  params?: QueryParams,
): {
  itens: T[];
  carregando: boolean;
  erro: string | null;
  recarregar: () => Promise<void>;
} {
  const [itens, setItens] = useState<T[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  const chave = JSON.stringify(params ?? {});

  const recarregar = useCallback(async () => {
    setCarregando(true);
    setErro(null);
    try {
      const coletados: T[] = [];
      let pagina = 1;
      let totalPaginas = 1;
      do {
        const resposta = await apiListar<T>(caminho, {
          ...(params ?? {}),
          page: pagina,
          per_page: TAMANHO_PAGINA,
        });
        coletados.push(...resposta.data);
        totalPaginas = Math.max(resposta.meta?.total_pages ?? 1, 1);
        pagina += 1;
      } while (pagina <= totalPaginas && coletados.length < LIMITE_ITENS);
      setItens(coletados.slice(0, LIMITE_ITENS));
    } catch (capturado) {
      setErro(mensagemDeErro(capturado));
      setItens([]);
    } finally {
      setCarregando(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caminho, chave]);

  useEffect(() => {
    void recarregar();
  }, [recarregar]);

  return { itens, carregando, erro, recarregar };
}
