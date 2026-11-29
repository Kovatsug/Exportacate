'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import type { Fazenda } from '@/lib/types';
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
  localizacao: string;
  produtor_responsavel: string;
}

const FORMULARIO_VAZIO: Formulario = {
  nome: '',
  localizacao: '',
  produtor_responsavel: '',
};

export default function FazendasPage() {
  const toast = useToast();
  const [busca, setBusca] = useState('');
  const buscaDebounced = useDebounce(busca);

  const listagem = useListagem<Fazenda>('/fazendas', { q: buscaDebounced });

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Fazenda | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Fazenda | null>(null);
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

  const abrirEdicao = (fazenda: Fazenda) => {
    setEditando(fazenda);
    setFormulario({
      nome: fazenda.nome,
      localizacao: fazenda.localizacao,
      produtor_responsavel: fazenda.produtor_responsavel,
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    try {
      if (editando) {
        await apiPut<Fazenda>(`/fazendas/${editando.id}`, formulario);
        toast.success('Fazenda atualizada', `Os dados de "${formulario.nome}" foram salvos.`);
      } else {
        await apiPost<Fazenda>('/fazendas', formulario);
        toast.success('Fazenda cadastrada', `"${formulario.nome}" foi criada com sucesso.`);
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
      await apiDelete(`/fazendas/${excluindo.id}`);
      toast.success('Fazenda excluída', `"${excluindo.nome}" foi removida.`);
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<Fazenda>[] = [
    {
      key: 'nome',
      header: 'Nome',
      sortable: true,
      render: (fazenda) => (
        <span className="font-medium text-gray-900">{fazenda.nome}</span>
      ),
    },
    { key: 'localizacao', header: 'Localização', sortable: true },
    { key: 'produtor_responsavel', header: 'Produtor responsável', sortable: true },
    {
      key: 'pomares_count',
      header: 'Pomares',
      align: 'right',
      render: (fazenda) => String(fazenda.pomares_count ?? 0),
    },
    {
      key: 'lotes_count',
      header: 'Lotes',
      align: 'right',
      render: (fazenda) => String(fazenda.lotes_count ?? 0),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (fazenda) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(fazenda)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(fazenda)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Fazendas"
        description="Cadastro das fazendas produtoras e sua produção consolidada."
        actions={<Button onClick={abrirNovo}>Nova fazenda</Button>}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-gray-100 px-4 py-3 sm:flex-row sm:items-center">
          <div className="flex-1">
            <Input
              value={busca}
              onChange={(evento) => setBusca(evento.target.value)}
              placeholder="Buscar por nome ou localização…"
              aria-label="Buscar fazendas"
            />
          </div>
          <Input
            value={String(listagem.filtros.produtor_responsavel ?? '')}
            onChange={(evento) => listagem.definirFiltro('produtor_responsavel', evento.target.value)}
            placeholder="Produtor responsável"
            aria-label="Filtrar por produtor responsável"
            className="sm:w-64"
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
            rowKey={(fazenda) => fazenda.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="🌱"
                title="Nenhuma fazenda encontrada"
                description="Cadastre a primeira fazenda para começar a registrar a produção."
                action={<Button onClick={abrirNovo}>Nova fazenda</Button>}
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
        title={editando ? 'Editar fazenda' : 'Nova fazenda'}
        description={
          editando ? 'Atualize os dados da fazenda.' : 'Informe os dados da nova fazenda.'
        }
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-fazenda">
              {editando ? 'Salvar alterações' : 'Cadastrar fazenda'}
            </Button>
          </>
        }
      >
        <form
          id="form-fazenda"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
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
          <FormField label="Localização" htmlFor="localizacao" required error={erros.localizacao}>
            <Input
              id="localizacao"
              value={formulario.localizacao}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, localizacao: evento.target.value }))
              }
              invalid={Boolean(erros.localizacao)}
              maxLength={255}
              required
            />
          </FormField>
          <FormField
            label="Produtor responsável"
            htmlFor="produtor_responsavel"
            required
            error={erros.produtor_responsavel}
          >
            <Input
              id="produtor_responsavel"
              value={formulario.produtor_responsavel}
              onChange={(evento) =>
                setFormulario((atual) => ({
                  ...atual,
                  produtor_responsavel: evento.target.value,
                }))
              }
              invalid={Boolean(erros.produtor_responsavel)}
              maxLength={150}
              required
            />
          </FormField>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir fazenda"
        message={`Tem certeza que deseja excluir a fazenda "${excluindo?.nome}"? A exclusão só é permitida quando não há pomares vinculados.`}
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
