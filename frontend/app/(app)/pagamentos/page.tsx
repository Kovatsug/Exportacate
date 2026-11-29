'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatCurrency, formatDate, formatEnumLabel } from '@/lib/format';
import type { Pagamento, Pedido } from '@/lib/types';
import { useListagem } from '@/hooks/useListagem';
import { useOpcoes } from '@/hooks/useOpcoes';
import { StatusBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Column, DataTable } from '@/components/ui/DataTable';
import { FormField, Input, Select, Textarea } from '@/components/ui/Form';
import { Modal, ConfirmDialog } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Pagination } from '@/components/ui/Pagination';
import { EmptyState, ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';

interface Formulario {
  pedido_id: string;
  valor: string;
  data_vencimento: string;
  status: string;
  data_pagamento: string;
  forma_pagamento: string;
  observacoes: string;
}

const FORMULARIO_VAZIO: Formulario = {
  pedido_id: '',
  valor: '',
  data_vencimento: '',
  status: 'PENDENTE',
  data_pagamento: '',
  forma_pagamento: '',
  observacoes: '',
};

const TRANSICOES: Record<string, string[]> = {
  PENDENTE: ['ATRASADO', 'PAGO'],
  ATRASADO: ['PAGO'],
  PAGO: [],
};

// Data de hoje (AAAA-MM-DD): a API nao aceita pagamento com data futura.
const HOJE = new Date().toISOString().slice(0, 10);

export default function PagamentosPage() {
  const toast = useToast();
  const listagem = useListagem<Pagamento>('/pagamentos');
  const pedidos = useOpcoes<Pedido>('/pedidos');

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Pagamento | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Pagamento | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  const [modalStatus, setModalStatus] = useState<Pagamento | null>(null);
  const [novoStatus, setNovoStatus] = useState('');
  const [dataPagamento, setDataPagamento] = useState('');
  const [salvandoStatus, setSalvandoStatus] = useState(false);

  // Na edicao so entram o status atual e as transicoes validas (a API recusa
  // qualquer outra mudanca de status com 422).
  const statusDisponiveis = editando
    ? [String(editando.status), ...(TRANSICOES[String(editando.status)] ?? [])]
    : ['PENDENTE', 'ATRASADO', 'PAGO'];

  useEffect(() => {
    if (!editando) {
      setFormulario((atual) => ({ ...atual, pedido_id: String(listagem.filtros.pedido_id ?? '') }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listagem.filtros.pedido_id]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      ...FORMULARIO_VAZIO,
      pedido_id: String(listagem.filtros.pedido_id ?? ''),
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (pagamento: Pagamento) => {
    setEditando(pagamento);
    setFormulario({
      pedido_id: pagamento.pedido_id,
      valor: String(pagamento.valor),
      data_vencimento: pagamento.data_vencimento,
      status: pagamento.status,
      data_pagamento: pagamento.data_pagamento ?? '',
      forma_pagamento: pagamento.forma_pagamento ?? '',
      observacoes: pagamento.observacoes ?? '',
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const quitado = editando?.status === 'PAGO';
    const payload: Record<string, unknown> = {};
    if (!quitado) {
      // Em pagamento quitado o valor e o vencimento sao historico (a API
      // recusa a alteracao com 422).
      payload.pedido_id = formulario.pedido_id;
      payload.valor = Number(formulario.valor);
      payload.data_vencimento = formulario.data_vencimento;
    }
    if (editando) {
      payload.status = formulario.status;
      if (formulario.status === 'PAGO' && formulario.data_pagamento) {
        payload.data_pagamento = formulario.data_pagamento;
      }
      if (formulario.forma_pagamento) payload.forma_pagamento = formulario.forma_pagamento;
      if (formulario.observacoes) payload.observacoes = formulario.observacoes;
    } else {
      if (formulario.status !== 'PENDENTE') {
        payload.status = formulario.status;
      }
      if (formulario.status === 'PAGO' && formulario.data_pagamento) {
        payload.data_pagamento = formulario.data_pagamento;
      }
      if (formulario.forma_pagamento) payload.forma_pagamento = formulario.forma_pagamento;
      if (formulario.observacoes) payload.observacoes = formulario.observacoes;
    }

    try {
      if (editando) {
        await apiPut<Pagamento>(`/pagamentos/${editando.id}`, payload);
        toast.success('Pagamento atualizado', 'Pagamento salvo com sucesso.');
      } else {
        await apiPost<Pagamento>('/pagamentos', payload);
        toast.success('Pagamento registrado', 'Pagamento criado com sucesso.');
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

  const salvarStatus = async () => {
    if (!modalStatus) {
      return;
    }
    setSalvandoStatus(true);
    try {
      const payload: Record<string, unknown> = { status: novoStatus };
      if (novoStatus === 'PAGO' && dataPagamento) {
        payload.data_pagamento = dataPagamento;
      }
      await apiPost<Pagamento>(`/pagamentos/${modalStatus.id}/status`, payload);
      toast.success('Status atualizado', `Pagamento marcado como ${formatEnumLabel(novoStatus)}.`);
      setModalStatus(null);
      setNovoStatus('');
      setDataPagamento('');
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível alterar o status', mensagemDeErro(capturado));
    } finally {
      setSalvandoStatus(false);
    }
  };

  const confirmarExclusao = async () => {
    if (!excluindo) {
      return;
    }
    setExcluindoLoading(true);
    try {
      await apiDelete(`/pagamentos/${excluindo.id}`);
      toast.success('Pagamento excluído', 'Pagamento removido com sucesso.');
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const nomeDoPedido = (pedidoId: string) => {
    const pedido = pedidos.itens.find((item) => item.id === pedidoId);
    if (!pedido) {
      return pedidoId.slice(0, 8);
    }
    return pedido.cliente_nome ?? 'Pedido sem cliente';
  };

  const colunas: Column<Pagamento>[] = [
    {
      key: 'pedido_id',
      header: 'Pedido',
      render: (pagamento) => (
        <span className="font-medium text-gray-900">{nomeDoPedido(pagamento.pedido_id)}</span>
      ),
    },
    {
      key: 'valor',
      header: 'Valor',
      align: 'right',
      sortable: true,
      render: (pagamento) => formatCurrency(pagamento.valor),
    },
    {
      key: 'data_vencimento',
      header: 'Vencimento',
      sortable: true,
      render: (pagamento) => formatDate(pagamento.data_vencimento),
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (pagamento) => (
        <div className="flex items-center justify-end gap-2">
          {pagamento.atrasado ? <StatusBadge value="ATRASADO" label="Atrasado" /> : null}
          <StatusBadge value={pagamento.status} label={formatEnumLabel(pagamento.status)} />
        </div>
      ),
    },
    {
      key: 'data_pagamento',
      header: 'Pago em',
      render: (pagamento) => formatDate(pagamento.data_pagamento),
    },
    {
      key: 'dias_atraso',
      header: 'Atraso',
      align: 'right',
      render: (pagamento) =>
        pagamento.dias_atraso && pagamento.dias_atraso > 0
          ? `${pagamento.dias_atraso} dia(s)`
          : '—',
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (pagamento) => {
        const transicoes = TRANSICOES[String(pagamento.status)] ?? [];
        return (
          <div className="flex justify-end gap-2">
            {transicoes.length > 0 ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setModalStatus(pagamento);
                  setNovoStatus(transicoes[0]);
                  setDataPagamento(transicoes[0] === 'PAGO' ? new Date().toISOString().slice(0, 10) : '');
                }}
              >
                Status
              </Button>
            ) : null}
            <Button variant="secondary" size="sm" onClick={() => abrirEdicao(pagamento)}>
              Editar
            </Button>
            {pagamento.status === 'PAGO' ? null : (
              <Button variant="ghost" size="sm" onClick={() => setExcluindo(pagamento)}>
                Excluir
              </Button>
            )}
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Pagamentos"
        description="Cobrança dos pedidos, com vencimento, atraso e forma de pagamento."
        actions={<Button onClick={abrirNovo}>Novo pagamento</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
          <Select
            value={String(listagem.filtros.status ?? '')}
            onChange={(evento) => listagem.definirFiltro('status', evento.target.value)}
            aria-label="Filtrar por status"
          >
            <option value="">Todos os status</option>
            <option value="PENDENTE">Pendente</option>
            <option value="ATRASADO">Atrasado</option>
            <option value="PAGO">Pago</option>
          </Select>
          <Select
            value={String(listagem.filtros.pedido_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('pedido_id', evento.target.value)}
            aria-label="Filtrar por pedido"
          >
            <option value="">Todos os pedidos</option>
            {pedidos.itens.map((pedido) => (
              <option key={pedido.id} value={pedido.id}>
                {pedido.cliente_nome ?? 'Pedido sem cliente'}
              </option>
            ))}
          </Select>
          <Input
            type="date"
            value={String(listagem.filtros.vencimento_inicio ?? '')}
            onChange={(evento) => listagem.definirFiltro('vencimento_inicio', evento.target.value)}
            aria-label="Vencimento a partir de"
          />
          <Input
            type="date"
            value={String(listagem.filtros.vencimento_fim ?? '')}
            onChange={(evento) => listagem.definirFiltro('vencimento_fim', evento.target.value)}
            aria-label="Vencimento até"
          />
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
            rowKey={(pagamento) => pagamento.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="💳"
                title="Nenhum pagamento encontrado"
                description="Registre o pagamento de um pedido para acompanhar a cobrança."
                action={<Button onClick={abrirNovo}>Novo pagamento</Button>}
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
        title={editando ? 'Editar pagamento' : 'Novo pagamento'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-pagamento">
              {editando ? 'Salvar alterações' : 'Registrar pagamento'}
            </Button>
          </>
        }
      >
        <form
          id="form-pagamento"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <FormField label="Pedido" htmlFor="pedido_id" required error={erros.pedido_id}>
            <Select
              id="pedido_id"
              value={formulario.pedido_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, pedido_id: evento.target.value }))
              }
              invalid={Boolean(erros.pedido_id)}
              disabled={Boolean(editando)}
              required
            >
              <option value="">Selecione o pedido…</option>
              {pedidos.itens.map((pedido) => (
                <option key={pedido.id} value={pedido.id}>
                  {pedido.cliente_nome ?? 'Pedido sem cliente'} — {formatCurrency(pedido.valor_total)}
                </option>
              ))}
            </Select>
          </FormField>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField
              label="Valor (USD)"
              htmlFor="valor"
              required
              error={erros.valor}
              hint={editando?.status === 'PAGO' ? 'Valor de pagamento quitado não pode ser alterado.' : undefined}
            >
              <Input
                id="valor"
                type="number"
                step="0.01"
                min="0.01"
                value={formulario.valor}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, valor: evento.target.value }))
                }
                invalid={Boolean(erros.valor)}
                disabled={editando?.status === 'PAGO'}
                required
              />
            </FormField>
            <FormField
              label="Data de vencimento"
              htmlFor="data_vencimento"
              required
              error={erros.data_vencimento}
              hint={
                editando?.status === 'PAGO' ? 'Vencimento de pagamento quitado não pode ser alterado.' : undefined
              }
            >
              <Input
                id="data_vencimento"
                type="date"
                value={formulario.data_vencimento}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, data_vencimento: evento.target.value }))
                }
                invalid={Boolean(erros.data_vencimento)}
                disabled={editando?.status === 'PAGO'}
                required
              />
            </FormField>
            <FormField
              label="Status"
              htmlFor="status"
              error={erros.status}
              hint={
                editando
                  ? 'A API só aceita transições válidas (o status também pode ser alterado na listagem).'
                  : undefined
              }
            >
              <Select
                id="status"
                value={formulario.status}
                onChange={(evento) => {
                  const status = evento.target.value;
                  setFormulario((atual) => ({
                    ...atual,
                    status,
                    // Ao marcar como PAGO, a data de pagamento e obrigatoria.
                    data_pagamento:
                      status === 'PAGO' && !atual.data_pagamento ? HOJE : atual.data_pagamento,
                  }));
                }}
                invalid={Boolean(erros.status)}
              >
                {statusDisponiveis.map((status) => (
                  <option key={status} value={status}>
                    {formatEnumLabel(status)}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField
              label="Data de pagamento"
              htmlFor="data_pagamento"
              error={erros.data_pagamento}
              hint="Obrigatória quando o status é PAGO (não pode ser uma data futura)."
            >
              <Input
                id="data_pagamento"
                type="date"
                max={HOJE}
                value={formulario.data_pagamento}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, data_pagamento: evento.target.value }))
                }
                invalid={Boolean(erros.data_pagamento)}
                disabled={formulario.status !== 'PAGO'}
                required={formulario.status === 'PAGO'}
              />
            </FormField>
            <FormField label="Forma de pagamento" htmlFor="forma_pagamento" error={erros.forma_pagamento}>
              <Input
                id="forma_pagamento"
                value={formulario.forma_pagamento}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, forma_pagamento: evento.target.value }))
                }
                invalid={Boolean(erros.forma_pagamento)}
                maxLength={100}
                placeholder="Ex.: Transferência bancária"
              />
            </FormField>
          </div>
          <FormField label="Observações" htmlFor="observacoes" error={erros.observacoes}>
            <Textarea
              id="observacoes"
              value={formulario.observacoes}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, observacoes: evento.target.value }))
              }
              invalid={Boolean(erros.observacoes)}
              maxLength={500}
            />
          </FormField>
        </form>
      </Modal>

      <Modal
        open={Boolean(modalStatus)}
        title="Alterar status do pagamento"
        onClose={() => setModalStatus(null)}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalStatus(null)} disabled={salvandoStatus}>
              Cancelar
            </Button>
            <Button onClick={() => void salvarStatus()} loading={salvandoStatus}>
              Alterar status
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <FormField label="Novo status" htmlFor="novo_status_pagamento" required>
            <Select
              id="novo_status_pagamento"
              value={novoStatus}
              onChange={(evento) => {
                const status = evento.target.value;
                setNovoStatus(status);
                // Ao marcar como PAGO, a data de pagamento e obrigatoria:
                // a API recusa data futura e usa hoje quando omitida.
                if (status === 'PAGO' && !dataPagamento) {
                  setDataPagamento(HOJE);
                }
              }}
              required
            >
              <option value="">Selecione…</option>
              {(TRANSICOES[String(modalStatus?.status)] ?? []).map((status) => (
                <option key={status} value={status}>
                  {formatEnumLabel(status)}
                </option>
              ))}
            </Select>
          </FormField>
          {novoStatus === 'PAGO' ? (
            <FormField label="Data de pagamento" htmlFor="data_pagamento_status" required>
              <Input
                id="data_pagamento_status"
                type="date"
                max={HOJE}
                value={dataPagamento}
                onChange={(evento) => setDataPagamento(evento.target.value)}
                required
              />
            </FormField>
          ) : null}
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir pagamento"
        message="Excluir este pagamento? Pagamentos já quitados não podem ser removidos."
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
