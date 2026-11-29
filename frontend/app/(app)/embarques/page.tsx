'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiGet, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatDate, formatEnumLabel, formatKg } from '@/lib/format';
import type { Embarque, Funcionario, Pedido } from '@/lib/types';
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
  data_saida: string;
  data_prevista_chegada: string;
  transportadora: string;
  navio_rota: string;
  status: string;
  responsavel_id: string;
  observacoes: string;
}

const FORMULARIO_VAZIO: Formulario = {
  data_saida: '',
  data_prevista_chegada: '',
  transportadora: '',
  navio_rota: '',
  status: 'PREPARACAO',
  responsavel_id: '',
  observacoes: '',
};

const TRANSICOES: Record<string, string[]> = {
  PREPARACAO: ['EM_TRANSITO', 'CANCELADO'],
  EM_TRANSITO: ['ENTREGUE', 'CANCELADO'],
  ENTREGUE: [],
  CANCELADO: [],
};

export default function EmbarquesPage() {
  const toast = useToast();
  const listagem = useListagem<Embarque>('/embarques');
  const responsaveis = useOpcoes<Funcionario>('/funcionarios', {
    cargo: 'RESPONSAVEL_EMBARQUE',
  });
  const pedidos = useOpcoes<Pedido>('/pedidos');

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Embarque | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Embarque | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  const [modalStatus, setModalStatus] = useState<Embarque | null>(null);
  const [novoStatus, setNovoStatus] = useState('');
  const [salvandoStatus, setSalvandoStatus] = useState(false);

  const [modalPedido, setModalPedido] = useState<Embarque | null>(null);
  const [pedidoSelecionado, setPedidoSelecionado] = useState('');
  const [quantidadeAtendida, setQuantidadeAtendida] = useState('');
  const [salvandoPedido, setSalvandoPedido] = useState(false);

  useEffect(() => {
    if (!editando) {
      setFormulario((atual) => ({
        ...atual,
        responsavel_id: String(listagem.filtros.responsavel_id ?? ''),
      }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listagem.filtros.responsavel_id]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      ...FORMULARIO_VAZIO,
      responsavel_id: String(listagem.filtros.responsavel_id ?? ''),
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (embarque: Embarque) => {
    setEditando(embarque);
    setFormulario({
      data_saida: embarque.data_saida,
      data_prevista_chegada: embarque.data_prevista_chegada ?? '',
      transportadora: embarque.transportadora,
      navio_rota: embarque.navio_rota ?? '',
      status: embarque.status,
      responsavel_id: embarque.responsavel_id,
      observacoes: embarque.observacoes ?? '',
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload: Record<string, unknown> = {
      data_saida: formulario.data_saida,
      transportadora: formulario.transportadora,
      responsavel_id: formulario.responsavel_id,
    };
    // O status nao vai no payload: a API aceita apenas PREPARACAO na criacao
    // e recusa o campo na edicao (a transicao tem endpoint proprio).
    if (formulario.data_prevista_chegada) {
      payload.data_prevista_chegada = formulario.data_prevista_chegada;
    }
    if (formulario.navio_rota) {
      payload.navio_rota = formulario.navio_rota;
    }
    if (formulario.observacoes) {
      payload.observacoes = formulario.observacoes;
    }
    try {
      if (editando) {
        await apiPut<Embarque>(`/embarques/${editando.id}`, payload);
        toast.success('Embarque atualizado', 'Dados do embarque salvos.');
      } else {
        await apiPost<Embarque>('/embarques', payload);
        toast.success('Embarque criado', 'Embarque registrado com sucesso.');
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
      await apiPost<Embarque>(`/embarques/${modalStatus.id}/status`, { status: novoStatus });
      toast.success('Status atualizado', `Embarque movido para ${formatEnumLabel(novoStatus)}.`);
      setModalStatus(null);
      setNovoStatus('');
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível alterar o status', mensagemDeErro(capturado));
    } finally {
      setSalvandoStatus(false);
    }
  };

  const salvarPedido = async () => {
    if (!modalPedido) {
      return;
    }
    setSalvandoPedido(true);
    try {
      await apiPost<Embarque>(`/embarques/${modalPedido.id}/pedidos`, {
        pedido_id: pedidoSelecionado,
        quantidade_atendida_kg: Number(quantidadeAtendida),
      });
      toast.success('Pedido vinculado', 'Quantidade atendida registrada.');
      setModalPedido(null);
      setPedidoSelecionado('');
      setQuantidadeAtendida('');
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível vincular o pedido', mensagemDeErro(capturado));
    } finally {
      setSalvandoPedido(false);
    }
  };

  const removerPedido = async (pedidoId: string) => {
    if (!modalPedido) {
      return;
    }
    setSalvandoPedido(true);
    try {
      await apiDelete(`/embarques/${modalPedido.id}/pedidos/${pedidoId}`);
      toast.success('Vínculo removido', 'Pedido desvinculado do embarque.');
      const atualizado = await apiGet<Embarque>(`/embarques/${modalPedido.id}`);
      setModalPedido(atualizado.data);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível remover o vínculo', mensagemDeErro(capturado));
    } finally {
      setSalvandoPedido(false);
    }
  };

  const confirmarExclusao = async () => {
    if (!excluindo) {
      return;
    }
    setExcluindoLoading(true);
    try {
      await apiDelete(`/embarques/${excluindo.id}`);
      toast.success('Embarque excluído', 'Embarque removido com sucesso.');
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
    return `${pedido.cliente_nome ?? 'Cliente'} — ${formatKg(pedido.quantidade_solicitada_kg)}`;
  };

  const colunas: Column<Embarque>[] = [
    {
      key: 'data_saida',
      header: 'Saída',
      sortable: true,
      render: (embarque) => formatDate(embarque.data_saida),
    },
    {
      key: 'transportadora',
      header: 'Transportadora',
      sortable: true,
      render: (embarque) => (
        <div>
          <span className="font-medium text-gray-900">{embarque.transportadora}</span>
          {embarque.navio_rota ? (
            <span className="block text-xs text-gray-500">{embarque.navio_rota}</span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (embarque) => (
        <StatusBadge value={embarque.status} label={formatEnumLabel(embarque.status)} />
      ),
    },
    {
      key: 'data_prevista_chegada',
      header: 'Chegada prevista',
      sortable: true,
      render: (embarque) => formatDate(embarque.data_prevista_chegada),
    },
    {
      key: 'responsavel_nome',
      header: 'Responsável',
      render: (embarque) => embarque.responsavel_nome ?? '—',
    },
    {
      key: 'peso_total_kg',
      header: 'Peso',
      align: 'right',
      render: (embarque) =>
        embarque.peso_total_kg === undefined ? '—' : formatKg(embarque.peso_total_kg),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (embarque) => {
        const transicoes = TRANSICOES[String(embarque.status)] ?? [];
        // A carga despachada e imutavel: fora de PREPARACAO a API recusa
        // edicao, vinculo de pedidos e exclusao (409).
        const emPreparacao = embarque.status === 'PREPARACAO';
        return (
          <div className="flex justify-end gap-2">
            {transicoes.length > 0 ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setModalStatus(embarque);
                  setNovoStatus(transicoes[0]);
                }}
              >
                Status
              </Button>
            ) : null}
            {emPreparacao ? (
              <Button variant="secondary" size="sm" onClick={() => abrirEdicao(embarque)}>
                Editar
              </Button>
            ) : null}
            {emPreparacao ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setModalPedido(embarque);
                  setPedidoSelecionado('');
                  setQuantidadeAtendida('');
                }}
              >
                Pedido
              </Button>
            ) : null}
            {emPreparacao ? (
              <Button variant="ghost" size="sm" onClick={() => setExcluindo(embarque)}>
                Excluir
              </Button>
            ) : null}
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Embarques"
        description="Saídas de carga com status, transportadora e pedidos atendidos."
        actions={<Button onClick={abrirNovo}>Novo embarque</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-5">
          <Select
            value={String(listagem.filtros.status ?? '')}
            onChange={(evento) => listagem.definirFiltro('status', evento.target.value)}
            aria-label="Filtrar por status"
          >
            <option value="">Todos os status</option>
            <option value="PREPARACAO">Em preparação</option>
            <option value="EM_TRANSITO">Em trânsito</option>
            <option value="ENTREGUE">Entregue</option>
            <option value="CANCELADO">Cancelado</option>
          </Select>
          <Select
            value={String(listagem.filtros.responsavel_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('responsavel_id', evento.target.value)}
            aria-label="Filtrar por responsável"
          >
            <option value="">Todos os responsáveis</option>
            {responsaveis.itens.map((funcionario) => (
              <option key={funcionario.id} value={funcionario.id}>
                {funcionario.nome}
              </option>
            ))}
          </Select>
          <Input
            value={String(listagem.filtros.transportadora ?? '')}
            onChange={(evento) => listagem.definirFiltro('transportadora', evento.target.value)}
            placeholder="Transportadora"
            aria-label="Filtrar por transportadora"
          />
          <Input
            type="date"
            value={String(listagem.filtros.data_inicio ?? '')}
            onChange={(evento) => listagem.definirFiltro('data_inicio', evento.target.value)}
            aria-label="Saída a partir de"
          />
          <Input
            type="date"
            value={String(listagem.filtros.data_fim ?? '')}
            onChange={(evento) => listagem.definirFiltro('data_fim', evento.target.value)}
            aria-label="Saída até"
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
            rowKey={(embarque) => embarque.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="🚢"
                title="Nenhum embarque encontrado"
                description="Crie um embarque para agrupar embalagens, documentos e pedidos."
                action={<Button onClick={abrirNovo}>Novo embarque</Button>}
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
        title={editando ? 'Editar embarque' : 'Novo embarque'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-embarque">
              {editando ? 'Salvar alterações' : 'Cadastrar embarque'}
            </Button>
          </>
        }
      >
        <form
          id="form-embarque"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField
              label="Data de saída"
              htmlFor="data_saida"
              required
              error={erros.data_saida}
            >
              <Input
                id="data_saida"
                type="date"
                value={formulario.data_saida}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, data_saida: evento.target.value }))
                }
                invalid={Boolean(erros.data_saida)}
                required
              />
            </FormField>
            <FormField
              label="Chegada prevista"
              htmlFor="data_prevista_chegada"
              error={erros.data_prevista_chegada}
              hint="Deve ser igual ou posterior à data de saída."
            >
              <Input
                id="data_prevista_chegada"
                type="date"
                value={formulario.data_prevista_chegada}
                onChange={(evento) =>
                  setFormulario((atual) => ({
                    ...atual,
                    data_prevista_chegada: evento.target.value,
                  }))
                }
                invalid={Boolean(erros.data_prevista_chegada)}
              />
            </FormField>
            <FormField
              label="Transportadora"
              htmlFor="transportadora"
              required
              error={erros.transportadora}
            >
              <Input
                id="transportadora"
                value={formulario.transportadora}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, transportadora: evento.target.value }))
                }
                invalid={Boolean(erros.transportadora)}
                maxLength={150}
                required
              />
            </FormField>
            <FormField label="Navio / rota" htmlFor="navio_rota" error={erros.navio_rota}>
              <Input
                id="navio_rota"
                value={formulario.navio_rota}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, navio_rota: evento.target.value }))
                }
                invalid={Boolean(erros.navio_rota)}
                maxLength={150}
              />
            </FormField>
            <FormField label="Responsável" htmlFor="responsavel_id" required error={erros.responsavel_id}>
              <Select
                id="responsavel_id"
                value={formulario.responsavel_id}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, responsavel_id: evento.target.value }))
                }
                invalid={Boolean(erros.responsavel_id)}
                required
              >
                <option value="">Selecione o responsável…</option>
                {responsaveis.itens.map((funcionario) => (
                  <option key={funcionario.id} value={funcionario.id}>
                    {funcionario.nome}
                  </option>
                ))}
              </Select>
            </FormField>
          </div>
          <FormField
            label="Status"
            htmlFor="status"
            error={erros.status}
            hint="O embarque nasce em “Em preparação”. Use “Alterar status” na listagem para avançar o embarque."
          >
            <Select id="status" value={formulario.status} disabled>
              <option value="PREPARACAO">Em preparação</option>
              <option value="EM_TRANSITO">Em trânsito</option>
              <option value="ENTREGUE">Entregue</option>
              <option value="CANCELADO">Cancelado</option>
            </Select>
          </FormField>
          <FormField label="Observações" htmlFor="observacoes" error={erros.observacoes}>
            <Textarea
              id="observacoes"
              value={formulario.observacoes}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, observacoes: evento.target.value }))
              }
              invalid={Boolean(erros.observacoes)}
              maxLength={2000}
            />
          </FormField>
        </form>
      </Modal>

      <Modal
        open={Boolean(modalStatus)}
        title="Alterar status do embarque"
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
        <FormField label="Novo status" htmlFor="novo_status" required>
          <Select
            id="novo_status"
            value={novoStatus}
            onChange={(evento) => setNovoStatus(evento.target.value)}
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
      </Modal>

      <Modal
        open={Boolean(modalPedido)}
        title="Vincular pedido ao embarque"
        description="Informe o pedido e a quantidade atendida por este embarque."
        onClose={() => setModalPedido(null)}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalPedido(null)} disabled={salvandoPedido}>
              Cancelar
            </Button>
            <Button onClick={() => void salvarPedido()} loading={salvandoPedido}>
              Vincular pedido
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <FormField label="Pedido" htmlFor="pedido_id" required>
            <Select
              id="pedido_id"
              value={pedidoSelecionado}
              onChange={(evento) => setPedidoSelecionado(evento.target.value)}
              required
            >
              <option value="">Selecione o pedido…</option>
              {pedidos.itens.map((pedido) => (
                <option key={pedido.id} value={pedido.id}>
                  {nomeDoPedido(pedido.id)}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Quantidade atendida (kg)" htmlFor="quantidade_atendida" required>
            <Input
              id="quantidade_atendida"
              type="number"
              step="0.01"
              min="0.01"
              value={quantidadeAtendida}
              onChange={(evento) => setQuantidadeAtendida(evento.target.value)}
              required
            />
          </FormField>
          {modalPedido?.pedidos?.length ? (
            <div className="rounded-lg border border-gray-200 p-3">
              <p className="mb-2 text-sm font-medium text-gray-700">Pedidos já vinculados</p>
              <ul className="space-y-2">
                {modalPedido.pedidos.map((vinculo) => (
                  <li key={vinculo.pedido_id} className="flex items-center justify-between gap-3">
                    <span className="text-sm text-gray-700">
                      {nomeDoPedido(vinculo.pedido_id)} — {formatKg(vinculo.quantidade_atendida_kg)}
                    </span>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void removerPedido(vinculo.pedido_id)}
                      disabled={salvandoPedido}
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
        title="Excluir embarque"
        message="Excluir este embarque? A exclusão não é permitida quando já houver pedido atendido."
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
