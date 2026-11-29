'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import type { Fazenda, Pomar } from '@/lib/types';
import { useDebounce, useListagem } from '@/hooks/useListagem';
import { useOpcoes } from '@/hooks/useOpcoes';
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
  fazenda_id: string;
  variedade: string;
  area_hectares: string;
}

const FORMULARIO_VAZIO: Formulario = {
  fazenda_id: '',
  variedade: '',
  area_hectares: '',
};

export default function PomaresPage() {
  const toast = useToast();
  const [busca, setBusca] = useState('');
  const buscaDebounced = useDebounce(busca);

  const listagem = useListagem<Pomar>('/pomares', { q: buscaDebounced });
  const fazendas = useOpcoes<Fazenda>('/fazendas');

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Pomar | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Pomar | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  useEffect(() => {
    listagem.definirFiltro('q', buscaDebounced);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buscaDebounced]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      fazenda_id: String(listagem.filtros.fazenda_id ?? ''),
      variedade: '',
      area_hectares: '',
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (pomar: Pomar) => {
    setEditando(pomar);
    setFormulario({
      fazenda_id: pomar.fazenda_id,
      variedade: pomar.variedade,
      area_hectares: String(pomar.area_hectares),
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload = {
      fazenda_id: formulario.fazenda_id,
      variedade: formulario.variedade,
      area_hectares: Number(formulario.area_hectares),
    };
    try {
      if (editando) {
        await apiPut<Pomar>(`/pomares/${editando.id}`, payload);
        toast.success('Pomar atualizado', `Pomar "${formulario.variedade}" salvo.`);
      } else {
        await apiPost<Pomar>('/pomares', payload);
        toast.success('Pomar cadastrado', `Pomar "${formulario.variedade}" criado com sucesso.`);
      }
      setModalAberto(false);
      await listagem.recarregar();
      await fazendas.recarregar();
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
      await apiDelete(`/pomares/${excluindo.id}`);
      toast.success('Pomar excluído', `Pomar "${excluindo.variedade}" foi removido.`);
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<Pomar>[] = [
    {
      key: 'variedade',
      header: 'Variedade',
      sortable: true,
      render: (pomar) => (
        <span className="font-medium text-gray-900">{pomar.variedade}</span>
      ),
    },
    {
      key: 'fazenda_nome',
      header: 'Fazenda',
      render: (pomar) => pomar.fazenda_nome ?? '—',
    },
    {
      key: 'area_hectares',
      header: 'Área (ha)',
      align: 'right',
      sortable: true,
      render: (pomar) => pomar.area_hectares.toLocaleString('pt-BR'),
    },
    {
      key: 'lotes_count',
      header: 'Lotes',
      align: 'right',
      render: (pomar) => String(pomar.lotes_count ?? 0),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (pomar) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(pomar)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(pomar)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Pomares"
        description="Pomares vinculados às fazendas, com variedade e área plantada."
        actions={<Button onClick={abrirNovo}>Novo pomar</Button>}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-gray-100 px-4 py-3 sm:flex-row sm:items-center">
          <div className="flex-1">
            <Input
              value={busca}
              onChange={(evento) => setBusca(evento.target.value)}
              placeholder="Buscar por variedade ou fazenda…"
              aria-label="Buscar pomares"
            />
          </div>
          <Select
            value={String(listagem.filtros.fazenda_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('fazenda_id', evento.target.value)}
            aria-label="Filtrar por fazenda"
            className="sm:w-64"
          >
            <option value="">Todas as fazendas</option>
            {fazendas.itens.map((fazenda) => (
              <option key={fazenda.id} value={fazenda.id}>
                {fazenda.nome}
              </option>
            ))}
          </Select>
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
            rowKey={(pomar) => pomar.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="🌳"
                title="Nenhum pomar encontrado"
                description="Cadastre pomares para registrar lotes de colheita."
                action={<Button onClick={abrirNovo}>Novo pomar</Button>}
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
        title={editando ? 'Editar pomar' : 'Novo pomar'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-pomar">
              {editando ? 'Salvar alterações' : 'Cadastrar pomar'}
            </Button>
          </>
        }
      >
        <form
          id="form-pomar"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <FormField label="Fazenda" htmlFor="fazenda_id" required error={erros.fazenda_id}>
            <Select
              id="fazenda_id"
              value={formulario.fazenda_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, fazenda_id: evento.target.value }))
              }
              invalid={Boolean(erros.fazenda_id)}
              required
            >
              <option value="">Selecione a fazenda…</option>
              {fazendas.itens.map((fazenda) => (
                <option key={fazenda.id} value={fazenda.id}>
                  {fazenda.nome}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Variedade" htmlFor="variedade" required error={erros.variedade}>
            <Input
              id="variedade"
              value={formulario.variedade}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, variedade: evento.target.value }))
              }
              invalid={Boolean(erros.variedade)}
              maxLength={50}
              placeholder="Ex.: Breda"
              required
            />
          </FormField>
          <FormField
            label="Área (hectares)"
            htmlFor="area_hectares"
            required
            error={erros.area_hectares}
          >
            <Input
              id="area_hectares"
              type="number"
              step="0.01"
              min="0"
              value={formulario.area_hectares}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, area_hectares: evento.target.value }))
              }
              invalid={Boolean(erros.area_hectares)}
              required
            />
          </FormField>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir pomar"
        message={`Excluir o pomar "${excluindo?.variedade}"? A exclusão só é permitida quando não há lotes vinculados.`}
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
