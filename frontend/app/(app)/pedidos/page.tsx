'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatCurrency, formatDate, formatEnumLabel, formatKg, formatUnitPrice } from '@/lib/format';
import type { ClienteImportador, Pedido } from '@/lib/types';
import { useListagem } from '@/hooks/useListagem';
import { useOpcoes } from '@/hooks/useOpcoes';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Column, DataTable } from '@/components/ui/DataTable';
import { FormField, Input, Select } from '@/components/ui/Form';
import { Modal, ConfirmDialog } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Pagination } from '@/components/ui/Pagination';
import { EmptyState, ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';

interface Formulario {
  cliente_id: string;
  quantidade_solicitada_kg: string;
  preco_acordado_por_kg: string;
  prazo_entrega: string;
}

const FORMULARIO_VAZIO: Formulario = {
  cliente_id: '',
  quantidade_solicitada_kg: '',
  preco_acordado_por_kg: '',
  prazo_entrega: '',
};

export default function PedidosPage() {
  const toast = useToast();
  const listagem = useListagem<Pedido>('/pedidos');
  const clientes = useOpcoes<ClienteImportador>('/clientes');

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Pedido | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Pedido | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  useEffect(() => {
    if (!editando) {
      setFormulario((atual) => ({ ...atual, cliente_id: String(listagem.filtros.cliente_id ?? '') }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listagem.filtros.cliente_id]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      ...FORMULARIO_VAZIO,
      cliente_id: String(listagem.filtros.cliente_id ?? ''),
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (pedido: Pedido) => {
    setEditando(pedido);
    setFormulario({
      cliente_id: pedido.cliente_id,
      quantidade_solicitada_kg: String(pedido.quantidade_solicitada_kg),
      preco_acordado_por_kg: String(pedido.preco_acordado_por_kg),
      prazo_entrega: pedido.prazo_entrega,
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload = {
      cliente_id: formulario.cliente_id,
      quantidade_solicitada_kg: Number(formulario.quantidade_solicitada_kg),
      preco_acordado_por_kg: Number(formulario.preco_acordado_por_kg),
      prazo_entrega: formulario.prazo_entrega,
    };
    try {
      if (editando) {
        await apiPut<Pedido>(`/pedidos/${editando.id}`, payload);
        toast.success('Pedido atualizado', 'Pedido salvo com sucesso.');
      } else {
        await apiPost<Pedido>('/pedidos', payload);
        toast.success('Pedido criado', 'Pedido registrado com sucesso.');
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

  const confirmarExclusao = async () => {
    if (!excluindo) {
      return;
    }
    setExcluindoLoading(true);
    try {
      await apiDelete(`/pedidos/${excluindo.id}`);
      toast.success('Pedido excluído', 'Pedido removido com sucesso.');
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<Pedido>[] = [
    {
      key: 'cliente_nome',
      header: 'Cliente',
      render: (pedido) => (
        <span className="font-medium text-gray-900">{pedido.cliente_nome ?? '—'}</span>
      ),
    },
    {
      key: 'prazo_entrega',
      header: 'Prazo',
      sortable: true,
      render: (pedido) => formatDate(pedido.prazo_entrega),
    },
    {
      key: 'quantidade_solicitada_kg',
      header: 'Solicitado',
      align: 'right',
      sortable: true,
      render: (pedido) => formatKg(pedido.quantidade_solicitada_kg),
    },
    {
      key: 'quantidade_atendida_kg',
      header: 'Atendido',
      align: 'right',
      render: (pedido) => formatKg(pedido.quantidade_atendida_kg ?? 0),
    },
    {
      key: 'saldo_kg',
      header: 'Saldo',
      align: 'right',
      render: (pedido) => formatKg(pedido.saldo_kg ?? 0),
    },
    {
      key: 'preco_acordado_por_kg',
      header: 'Preço/kg',
      align: 'right',
      sortable: true,
      render: (pedido) => formatUnitPrice(pedido.preco_acordado_por_kg),
    },
    {
      key: 'valor_total',
      header: 'Valor total',
      align: 'right',
      render: (pedido) => formatCurrency(pedido.valor_total),
    },
    {
      key: 'pagamento',
      header: 'Pagamento',
      render: (pedido) =>
        pedido.pagamento ? (
          <div className="flex items-center gap-2">
            {pedido.pagamento.atrasado ? <StatusBadge value="ATRASADO" label="Atrasado" /> : null}
            <StatusBadge
              value={pedido.pagamento.status}
              label={formatEnumLabel(pedido.pagamento.status)}
            />
          </div>
        ) : (
          <Badge tone="warning">Sem pagamento</Badge>
        ),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (pedido) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(pedido)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(pedido)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Pedidos"
        description="Pedidos dos importadores, com quantidades solicitadas e attendidas."
        actions={<Button onClick={abrirNovo}>Novo pedido</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
          <Select
            value={String(listagem.filtros.cliente_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('cliente_id', evento.target.value)}
            aria-label="Filtrar por cliente"
          >
            <option value="">Todos os clientes</option>
            {clientes.itens.map((cliente) => (
              <option key={cliente.id} value={cliente.id}>
                {cliente.nome}
              </option>
            ))}
          </Select>
          <Select
            value={String(listagem.filtros.status_pagamento ?? '')}
            onChange={(evento) => listagem.definirFiltro('status_pagamento', evento.target.value)}
            aria-label="Filtrar por status de pagamento"
          >
            <option value="">Todos os pagamentos</option>
            <option value="PENDENTE">Pendente</option>
            <option value="ATRASADO">Atrasado</option>
            <option value="PAGO">Pago</option>
          </Select>
          <Input
            type="date"
            value={String(listagem.filtros.prazo_inicio ?? '')}
            onChange={(evento) => listagem.definirFiltro('prazo_inicio', evento.target.value)}
            aria-label="Prazo a partir de"
          />
          <Input
            type="date"
            value={String(listagem.filtros.prazo_fim ?? '')}
            onChange={(evento) => listagem.definirFiltro('prazo_fim', evento.target.value)}
            aria-label="Prazo até"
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
            rowKey={(pedido) => pedido.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="📄"
                title="Nenhum pedido encontrado"
                description="Crie pedidos para vincular a produção aos clientes importadores."
                action={<Button onClick={abrirNovo}>Novo pedido</Button>}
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
        title={editando ? 'Editar pedido' : 'Novo pedido'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-pedido">
              {editando ? 'Salvar alterações' : 'Cadastrar pedido'}
            </Button>
          </>
        }
      >
        <form
          id="form-pedido"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <FormField label="Cliente" htmlFor="cliente_id" required error={erros.cliente_id}>
            <Select
              id="cliente_id"
              value={formulario.cliente_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, cliente_id: evento.target.value }))
              }
              invalid={Boolean(erros.cliente_id)}
              required
            >
              <option value="">Selecione o cliente…</option>
              {clientes.itens.map((cliente) => (
                <option key={cliente.id} value={cliente.id}>
                  {cliente.nome}
                </option>
              ))}
            </Select>
          </FormField>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField
              label="Quantidade solicitada (kg)"
              htmlFor="quantidade_solicitada_kg"
              required
              error={erros.quantidade_solicitada_kg}
              hint={
                editando?.pagamento
                  ? 'Pedido com pagamento: o valor total não pode ficar abaixo do valor já pago.'
                  : undefined
              }
            >
              <Input
                id="quantidade_solicitada_kg"
                type="number"
                step="0.01"
                min="0.01"
                value={formulario.quantidade_solicitada_kg}
                onChange={(evento) =>
                  setFormulario((atual) => ({
                    ...atual,
                    quantidade_solicitada_kg: evento.target.value,
                  }))
                }
                invalid={Boolean(erros.quantidade_solicitada_kg)}
                required
              />
            </FormField>
            <FormField
              label="Preço acordado por kg (USD)"
              htmlFor="preco_acordado_por_kg"
              required
              error={erros.preco_acordado_por_kg}
              hint={
                editando?.pagamento
                  ? 'Pedido com pagamento: o valor total não pode ficar abaixo do valor já pago.'
                  : undefined
              }
            >
              <Input
                id="preco_acordado_por_kg"
                type="number"
                step="0.0001"
                min="0.0001"
                value={formulario.preco_acordado_por_kg}
                onChange={(evento) =>
                  setFormulario((atual) => ({
                    ...atual,
                    preco_acordado_por_kg: evento.target.value,
                  }))
                }
                invalid={Boolean(erros.preco_acordado_por_kg)}
                required
              />
            </FormField>
            <FormField
              label="Prazo de entrega"
              htmlFor="prazo_entrega"
              required
              error={erros.prazo_entrega}
            >
              <Input
                id="prazo_entrega"
                type="date"
                value={formulario.prazo_entrega}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, prazo_entrega: evento.target.value }))
                }
                invalid={Boolean(erros.prazo_entrega)}
                required
              />
            </FormField>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir pedido"
        message="Excluir este pedido? A exclusão não é permitida quando já houver pagamento ou embarques vinculados."
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
