'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import type { ClienteImportador } from '@/lib/types';
import { useDebounce, useListagem } from '@/hooks/useListagem';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Column, DataTable } from '@/components/ui/DataTable';
import { FormField, Input } from '@/components/ui/Form';
import { Modal, ConfirmDialog } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Pagination } from '@/components/ui/Pagination';
import { EmptyState, ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';

interface Formulario {
  nome: string;
  pais: string;
  contato_nome: string;
  contato_email: string;
  contato_telefone: string;
  endereco: string;
}

const FORMULARIO_VAZIO: Formulario = {
  nome: '',
  pais: '',
  contato_nome: '',
  contato_email: '',
  contato_telefone: '',
  endereco: '',
};

export default function ClientesPage() {
  const toast = useToast();
  const [busca, setBusca] = useState('');
  const buscaDebounced = useDebounce(busca);

  const listagem = useListagem<ClienteImportador>('/clientes', { q: buscaDebounced });

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<ClienteImportador | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<ClienteImportador | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  useEffect(() => {
    listagem.definirFiltro('q', buscaDebounced);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buscaDebounced]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario(FORMULARIO_VAZIO);
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (cliente: ClienteImportador) => {
    setEditando(cliente);
    setFormulario({
      nome: cliente.nome,
      pais: cliente.pais,
      contato_nome: cliente.contato_nome ?? '',
      contato_email: cliente.contato_email ?? '',
      contato_telefone: cliente.contato_telefone ?? '',
      endereco: cliente.endereco ?? '',
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload: Record<string, unknown> = {
      nome: formulario.nome,
      pais: formulario.pais,
    };
    if (formulario.contato_nome) payload.contato_nome = formulario.contato_nome;
    if (formulario.contato_email) payload.contato_email = formulario.contato_email;
    if (formulario.contato_telefone) payload.contato_telefone = formulario.contato_telefone;
    if (formulario.endereco) payload.endereco = formulario.endereco;

    try {
      if (editando) {
        await apiPut<ClienteImportador>(`/clientes/${editando.id}`, payload);
        toast.success('Cliente atualizado', 'Dados do cliente salvos.');
      } else {
        await apiPost<ClienteImportador>('/clientes', payload);
        toast.success('Cliente cadastrado', `"${formulario.nome}" foi cadastrado com sucesso.`);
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
      await apiDelete(`/clientes/${excluindo.id}`);
      toast.success('Cliente excluído', `"${excluindo.nome}" foi removido.`);
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<ClienteImportador>[] = [
    {
      key: 'nome',
      header: 'Cliente',
      sortable: true,
      render: (cliente) => (
        <div>
          <span className="font-medium text-gray-900">{cliente.nome}</span>
          {cliente.contato_nome ? (
            <span className="block text-xs text-gray-500">{cliente.contato_nome}</span>
          ) : null}
        </div>
      ),
    },
    { key: 'pais', header: 'País', sortable: true },
    {
      key: 'contato_email',
      header: 'Contato',
      render: (cliente) => (
        <div className="text-xs text-gray-600">
          {cliente.contato_email ?? '—'}
          {cliente.contato_telefone ? (
            <span className="block">{cliente.contato_telefone}</span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'pedidos_count',
      header: 'Pedidos',
      align: 'right',
      render: (cliente) => String(cliente.pedidos_count ?? 0),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (cliente) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(cliente)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(cliente)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Clientes importadores"
        description="Dados comerciais dos importadores e seus contatos."
        actions={<Button onClick={abrirNovo}>Novo cliente</Button>}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-gray-100 px-4 py-3 sm:flex-row sm:items-center">
          <div className="flex-1">
            <Input
              value={busca}
              onChange={(evento) => setBusca(evento.target.value)}
              placeholder="Buscar por nome…"
              aria-label="Buscar clientes"
            />
          </div>
          <Input
            value={String(listagem.filtros.pais ?? '')}
            onChange={(evento) => listagem.definirFiltro('pais', evento.target.value)}
            placeholder="País"
            aria-label="Filtrar por país"
            className="sm:w-56"
          />
          <Button
            variant="secondary"
            onClick={() => {
              setBusca('');
              listagem.limparFiltros();
            }}
          >
            Limpar
          </Button>
        </div>

        {listagem.erro ? (
          <ErrorState message={listagem.erro} onRetry={() => void listagem.recarregar()} />
        ) : (
          <DataTable
            columns={colunas}
            rows={listagem.itens}
            rowKey={(cliente) => cliente.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="🌍"
                title="Nenhum cliente encontrado"
                description="Cadastre os importadores para gerar pedidos."
                action={<Button onClick={abrirNovo}>Novo cliente</Button>}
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
        title={editando ? 'Editar cliente' : 'Novo cliente'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-cliente">
              {editando ? 'Salvar alterações' : 'Cadastrar cliente'}
            </Button>
          </>
        }
      >
        <form
          id="form-cliente"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField label="Nome" htmlFor="nome" required error={erros.nome}>
              <Input
                id="nome"
                value={formulario.nome}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, nome: evento.target.value }))
                }
                invalid={Boolean(erros.nome)}
                maxLength={150}
                required
              />
            </FormField>
            <FormField label="País" htmlFor="pais" required error={erros.pais}>
              <Input
                id="pais"
                value={formulario.pais}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, pais: evento.target.value }))
                }
                invalid={Boolean(erros.pais)}
                maxLength={100}
                required
              />
            </FormField>
            <FormField label="Contato" htmlFor="contato_nome" error={erros.contato_nome}>
              <Input
                id="contato_nome"
                value={formulario.contato_nome}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, contato_nome: evento.target.value }))
                }
                invalid={Boolean(erros.contato_nome)}
                maxLength={150}
              />
            </FormField>
            <FormField label="E-mail" htmlFor="contato_email" error={erros.contato_email}>
              <Input
                id="contato_email"
                type="email"
                value={formulario.contato_email}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, contato_email: evento.target.value }))
                }
                invalid={Boolean(erros.contato_email)}
                maxLength={150}
              />
            </FormField>
            <FormField label="Telefone" htmlFor="contato_telefone" error={erros.contato_telefone}>
              <Input
                id="contato_telefone"
                value={formulario.contato_telefone}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, contato_telefone: evento.target.value }))
                }
                invalid={Boolean(erros.contato_telefone)}
                maxLength={50}
              />
            </FormField>
            <FormField label="Endereço" htmlFor="endereco" error={erros.endereco}>
              <Input
                id="endereco"
                value={formulario.endereco}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, endereco: evento.target.value }))
                }
                invalid={Boolean(erros.endereco)}
                maxLength={255}
              />
            </FormField>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir cliente"
        message={`Excluir o cliente "${excluindo?.nome}"? A exclusão só é permitida quando não há pedidos vinculados.`}
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
