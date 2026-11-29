'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiGet, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatDate, formatEnumLabel, formatKg } from '@/lib/format';
import type { Embalagem, Embarque, LoteColheita } from '@/lib/types';
import { useListagem } from '@/hooks/useListagem';
import { useOpcoes } from '@/hooks/useOpcoes';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Column, DataTable } from '@/components/ui/DataTable';
import { FormField, Input, Select } from '@/components/ui/Form';
import { Modal, ConfirmDialog } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Pagination } from '@/components/ui/Pagination';
import { EmptyState, ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';

interface LinhaLote {
  lote_id: string;
  quantidade_kg: string;
}

interface Formulario {
  embarque_id: string;
  tipo: string;
  quantidade_unidades: string;
  lotes: LinhaLote[];
}

const FORMULARIO_VAZIO: Formulario = {
  embarque_id: '',
  tipo: 'CAIXA',
  quantidade_unidades: '',
  lotes: [],
};

export default function EmbalagensPage() {
  const toast = useToast();
  const listagem = useListagem<Embalagem>('/embalagens');
  const embarques = useOpcoes<Embarque>('/embarques');
  const lotesAprovados = useOpcoes<LoteColheita>('/lotes', { status_qualidade: 'APROVADO' });

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Embalagem | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Embalagem | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  const [modalLote, setModalLote] = useState<Embalagem | null>(null);
  const [loteSelecionado, setLoteSelecionado] = useState('');
  const [quantidadeLote, setQuantidadeLote] = useState('');
  const [salvandoLote, setSalvandoLote] = useState(false);

  useEffect(() => {
    if (!editando) {
      setFormulario((atual) => ({ ...atual, embarque_id: String(listagem.filtros.embarque_id ?? '') }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listagem.filtros.embarque_id]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      ...FORMULARIO_VAZIO,
      embarque_id: String(listagem.filtros.embarque_id ?? ''),
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (embalagem: Embalagem) => {
    setEditando(embalagem);
    setFormulario({
      embarque_id: embalagem.embarque_id,
      tipo: embalagem.tipo,
      quantidade_unidades:
        embalagem.quantidade_unidades === null ? '' : String(embalagem.quantidade_unidades),
      lotes: [],
    });
    setErros({});
    setModalAberto(true);
  };

  const adicionarLoteNoFormulario = () => {
    if (!loteSelecionado || !quantidadeLote) {
      return;
    }
    setFormulario((atual) => ({
      ...atual,
      lotes: [
        ...atual.lotes.filter((linha) => linha.lote_id !== loteSelecionado),
        { lote_id: loteSelecionado, quantidade_kg: quantidadeLote },
      ],
    }));
    setLoteSelecionado('');
    setQuantidadeLote('');
  };

  const removerLoteDoFormulario = (loteId: string) => {
    setFormulario((atual) => ({
      ...atual,
      lotes: atual.lotes.filter((linha) => linha.lote_id !== loteId),
    }));
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    try {
      if (editando) {
        const payload: Record<string, unknown> = {
          tipo: formulario.tipo,
          // `null` limpa o campo; omitir o manteria o valor anterior. O campo
          // so vale para PALETE (a API recusa numero em CAIXA).
          quantidade_unidades:
            formulario.tipo === 'PALETE' && formulario.quantidade_unidades
              ? Number(formulario.quantidade_unidades)
              : null,
        };
        await apiPut<Embalagem>(`/embalagens/${editando.id}`, payload);
        toast.success('Embalagem atualizada', 'Dados da embalagem salvos.');
      } else {
        const payload: Record<string, unknown> = {
          embarque_id: formulario.embarque_id,
          tipo: formulario.tipo,
          quantidade_unidades:
            formulario.tipo === 'PALETE' && formulario.quantidade_unidades
              ? Number(formulario.quantidade_unidades)
              : null,
        };
        payload.lotes = formulario.lotes.map((linha) => ({
          lote_id: linha.lote_id,
          quantidade_kg: Number(linha.quantidade_kg),
        }));
        await apiPost<Embalagem>('/embalagens', payload);
        toast.success('Embalagem criada', 'Embalagem registrada com sucesso.');
      }
      setModalAberto(false);
      await listagem.recarregar();
    } catch (capturado) {
      if (capturado instanceof ApiError && capturado.details) {
        setErros(capturado.details);
      }
      toast.error('Não foi possível salvar', mensagemDeErro(capturado));
    } finally {
      setSalvando(false);
    }
  };

  const salvarLote = async () => {
    if (!modalLote) {
      return;
    }
    setSalvandoLote(true);
    try {
      await apiPost<Embalagem>(`/embalagens/${modalLote.id}/lotes`, {
        lote_id: loteSelecionado,
        quantidade_kg: Number(quantidadeLote),
      });
      toast.success('Lote adicionado', 'Quantidade embalada atualizada.');
      setModalLote(null);
      setLoteSelecionado('');
      setQuantidadeLote('');
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível adicionar o lote', mensagemDeErro(capturado));
    } finally {
      setSalvandoLote(false);
    }
  };

  const removerLoteVinculado = async (loteId: string) => {
    if (!modalLote) {
      return;
    }
    setSalvandoLote(true);
    try {
      await apiDelete(`/embalagens/${modalLote.id}/lotes/${loteId}`);
      toast.success('Lote removido', 'A embalagem foi recomposta.');
      const atualizada = await apiGet<Embalagem>(`/embalagens/${modalLote.id}`);
      setModalLote(atualizada.data);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível remover o lote', mensagemDeErro(capturado));
    } finally {
      setSalvandoLote(false);
    }
  };

  const confirmarExclusao = async () => {
    if (!excluindo) {
      return;
    }
    setExcluindoLoading(true);
    try {
      await apiDelete(`/embalagens/${excluindo.id}`);
      toast.success('Embalagem excluída', 'Embalagem removida com sucesso.');
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const nomeDoEmbarque = (embarqueId: string) => {
    const embarque = embarques.itens.find((item) => item.id === embarqueId);
    if (!embarque) {
      return embarqueId.slice(0, 8);
    }
    return `${formatDate(embarque.data_saida)} • ${embarque.transportadora}`;
  };

  // A composicao da carga fica bloqueada depois do despacho: a API recusa
  // criar, editar, excluir e vincular lotes (409). Quando o embarque nao esta
  // na lista carregada, a acao fica bloqueada (fail-closed).
  const embarqueEmPreparacao = (embarqueId: string) => {
    const embarque = embarques.itens.find((item) => item.id === embarqueId);
    return embarque?.status === 'PREPARACAO';
  };

  const embarquesEditaveis = embarques.itens.filter((embarque) => embarque.status === 'PREPARACAO');

  const nomeDoLote = (loteId: string) => {
    const lote = lotesAprovados.itens.find((item) => item.id === loteId);
    return lote ? `${formatDate(lote.data_colheita)} — ${lote.variedade}` : loteId.slice(0, 8);
  };

  const colunas: Column<Embalagem>[] = [
    {
      key: 'tipo',
      header: 'Tipo',
      sortable: true,
      render: (embalagem) => (
        <Badge tone={embalagem.tipo === 'PALETE' ? 'purple' : 'neutral'}>
          {formatEnumLabel(embalagem.tipo)}
        </Badge>
      ),
    },
    {
      key: 'embarque_id',
      header: 'Embarque',
      sortable: true,
      render: (embalagem) => nomeDoEmbarque(embalagem.embarque_id),
    },
    {
      key: 'peso_total_kg',
      header: 'Peso total',
      align: 'right',
      sortable: true,
      render: (embalagem) => formatKg(embalagem.peso_total_kg),
    },
    {
      key: 'quantidade_unidades',
      header: 'Unidades',
      align: 'right',
      render: (embalagem) =>
        embalagem.quantidade_unidades === null ? '—' : String(embalagem.quantidade_unidades),
    },
    {
      key: 'lotes',
      header: 'Lotes',
      align: 'right',
      render: (embalagem) => String(embalagem.lotes?.length ?? 0),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (embalagem) => {
        // A composicao da carga fica bloqueada depois do despacho (409).
        const emPreparacao = embarqueEmPreparacao(embalagem.embarque_id);
        return (
          <div className="flex justify-end gap-2">
            {emPreparacao ? (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setModalLote(embalagem);
                    setLoteSelecionado('');
                    setQuantidadeLote('');
                  }}
                >
                  Lote
                </Button>
                <Button variant="secondary" size="sm" onClick={() => abrirEdicao(embalagem)}>
                  Editar
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setExcluindo(embalagem)}>
                  Excluir
                </Button>
              </>
            ) : (
              <span className="text-xs text-gray-500">Carga despachada</span>
            )}
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Embalagens"
        description="Caixas e paletes vinculados aos embarques, com os lotes e quantidades embaladas."
        actions={<Button onClick={abrirNovo}>Nova embalagem</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-3">
          <Select
            value={String(listagem.filtros.embarque_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('embarque_id', evento.target.value)}
            aria-label="Filtrar por embarque"
          >
            <option value="">Todos os embarques</option>
            {embarques.itens.map((embarque) => (
              <option key={embarque.id} value={embarque.id}>
                {formatDate(embarque.data_saida)} — {embarque.transportadora}
              </option>
            ))}
          </Select>
          <Select
            value={String(listagem.filtros.tipo ?? '')}
            onChange={(evento) => listagem.definirFiltro('tipo', evento.target.value)}
            aria-label="Filtrar por tipo"
          >
            <option value="">Todos os tipos</option>
            <option value="CAIXA">Caixa</option>
            <option value="PALETE">Palete</option>
          </Select>
          <Button
            variant="secondary"
            onClick={() => listagem.limparFiltros()}
            className="justify-self-start"
          >
            Limpar filtros
          </Button>
        </div>

        {listagem.erro ? (
          <ErrorState message={listagem.erro} onRetry={() => void listagem.recarregar()} />
        ) : (
          <DataTable
            columns={colunas}
            rows={listagem.itens}
            rowKey={(embalagem) => embalagem.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="📦"
                title="Nenhuma embalagem registrada"
                description="Crie uma embalagem para vincular lotes aprovados a um embarque."
                action={<Button onClick={abrirNovo}>Nova embalagem</Button>}
              />
            }
          />
        )}

        <Pagination
          page={listagem.page}
          perPage={listagem.perPage}
          total={listagem.meta.total}
          onPageChange={listagem.irParaPagina}
          onPerPageChange={listagem.definirPerPage}
        />
      </Card>

      <Modal
        open={modalAberto}
        title={editando ? 'Editar embalagem' : 'Nova embalagem'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-embalagem">
              {editando ? 'Salvar alterações' : 'Cadastrar embalagem'}
            </Button>
          </>
        }
      >
        <form
          id="form-embalagem"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          {!editando ? (
            <FormField label="Embarque" htmlFor="embarque_id" required error={erros.embarque_id}>
              <Select
                id="embarque_id"
                value={formulario.embarque_id}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, embarque_id: evento.target.value }))
                }
                invalid={Boolean(erros.embarque_id)}
                required
              >
                <option value="">Selecione o embarque…</option>
                {embarquesEditaveis.map((embarque) => (
                  <option key={embarque.id} value={embarque.id}>
                    {formatDate(embarque.data_saida)} — {embarque.transportadora}
                  </option>
                ))}
              </Select>
            </FormField>
          ) : null}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField label="Tipo" htmlFor="tipo" required error={erros.tipo}>
              <Select
                id="tipo"
                value={formulario.tipo}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, tipo: evento.target.value }))
                }
                invalid={Boolean(erros.tipo)}
                required
              >
                <option value="CAIXA">Caixa</option>
                <option value="PALETE">Palete</option>
              </Select>
            </FormField>
            <FormField
              label="Quantidade de unidades"
              htmlFor="quantidade_unidades"
              error={erros.quantidade_unidades}
              hint="Aplicável apenas a paletes."
            >
              <Input
                id="quantidade_unidades"
                type="number"
                min="1"
                value={formulario.quantidade_unidades}
                onChange={(evento) =>
                  setFormulario((atual) => ({
                    ...atual,
                    quantidade_unidades: evento.target.value,
                  }))
                }
                invalid={Boolean(erros.quantidade_unidades)}
                disabled={formulario.tipo !== 'PALETE'}
              />
            </FormField>
          </div>

          {!editando ? (
            <div className="space-y-2 rounded-lg border border-gray-200 p-3">
              <p className="text-sm font-medium text-gray-700">Lotes embalados</p>
              <p className="text-xs text-gray-500">
                Somente lotes aprovados podem ser embalados. O peso total é recalculado pelo
                backend.
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Select
                  value={loteSelecionado}
                  onChange={(evento) => setLoteSelecionado(evento.target.value)}
                  aria-label="Selecionar lote"
                  className="flex-1"
                >
                  <option value="">Selecione o lote…</option>
                  {lotesAprovados.itens.map((lote) => (
                    <option key={lote.id} value={lote.id}>
                      {formatDate(lote.data_colheita)} — {lote.variedade} ({formatKg(lote.quantidade_kg)})
                    </option>
                  ))}
                </Select>
                <Input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={quantidadeLote}
                  onChange={(evento) => setQuantidadeLote(evento.target.value)}
                  placeholder="Quantidade (kg)"
                  aria-label="Quantidade embalada"
                  className="sm:w-40"
                />
                <Button variant="secondary" onClick={adicionarLoteNoFormulario}>
                  Adicionar
                </Button>
              </div>
              {formulario.lotes.length > 0 ? (
                <ul className="space-y-1">
                  {formulario.lotes.map((linha) => (
                    <li
                      key={linha.lote_id}
                      className="flex items-center justify-between gap-2 rounded bg-gray-50 px-2 py-1.5 text-sm"
                    >
                      <span className="truncate text-gray-700">{nomeDoLote(linha.lote_id)}</span>
                      <span className="flex items-center gap-2">
                        <span className="text-xs text-gray-600">{formatKg(Number(linha.quantidade_kg))}</span>
                        <button
                          type="button"
                          onClick={() => removerLoteDoFormulario(linha.lote_id)}
                          className="text-xs font-medium text-red-600 hover:underline"
                        >
                          Remover
                        </button>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </form>
      </Modal>

      <Modal
        open={Boolean(modalLote)}
        title="Adicionar lote à embalagem"
        description="Informe o lote e a quantidade embalada. O peso total é recalculado pelo backend."
        onClose={() => setModalLote(null)}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalLote(null)} disabled={salvandoLote}>
              Cancelar
            </Button>
            <Button onClick={() => void salvarLote()} loading={salvandoLote}>
              Adicionar lote
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <FormField label="Lote" htmlFor="lote_id" required>
            <Select
              id="lote_id"
              value={loteSelecionado}
              onChange={(evento) => setLoteSelecionado(evento.target.value)}
              required
            >
              <option value="">Selecione o lote…</option>
              {lotesAprovados.itens.map((lote) => (
                <option key={lote.id} value={lote.id}>
                  {formatDate(lote.data_colheita)} — {lote.variedade} ({formatKg(lote.quantidade_kg)})
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Quantidade (kg)" htmlFor="quantidade_lote" required>
            <Input
              id="quantidade_lote"
              type="number"
              step="0.01"
              min="0.01"
              value={quantidadeLote}
              onChange={(evento) => setQuantidadeLote(evento.target.value)}
              required
            />
          </FormField>
          {modalLote?.lotes?.length ? (
            <div className="rounded-lg border border-gray-200 p-3">
              <p className="mb-2 text-sm font-medium text-gray-700">Lotes já embalados</p>
              <ul className="space-y-2">
                {modalLote.lotes.map((vinculo) => (
                  <li key={vinculo.lote_id} className="flex items-center justify-between gap-3">
                    <span className="text-sm text-gray-700">
                      {nomeDoLote(vinculo.lote_id)} — {formatKg(vinculo.quantidade_kg)}
                    </span>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void removerLoteVinculado(vinculo.lote_id)}
                      disabled={salvandoLote}
                    >
                      Remover
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir embalagem"
        message="Excluir esta embalagem? Os lotes vinculados voltam a ficar disponíveis."
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
