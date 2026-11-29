'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatDate, formatEnumLabel, formatKg } from '@/lib/format';
import type { Fazenda, LoteColheita, Pomar } from '@/lib/types';
import { useDebounce, useListagem } from '@/hooks/useListagem';
import { useOpcoes } from '@/hooks/useOpcoes';
import { StatusBadge } from '@/components/ui/Badge';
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
  pomar_id: string;
  data_colheita: string;
  quantidade_kg: string;
  variedade: string;
}

const FORMULARIO_VAZIO: Formulario = {
  pomar_id: '',
  data_colheita: '',
  quantidade_kg: '',
  variedade: '',
};

export default function LotesPage() {
  const toast = useToast();
  const [busca, setBusca] = useState('');
  const buscaDebounced = useDebounce(busca);

  const listagem = useListagem<LoteColheita>('/lotes', { q: buscaDebounced });
  const pomares = useOpcoes<Pomar>('/pomares');
  const fazendas = useOpcoes<Fazenda>('/fazendas');

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<LoteColheita | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<LoteColheita | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  useEffect(() => {
    listagem.definirFiltro('q', buscaDebounced);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buscaDebounced]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      pomar_id: String(listagem.filtros.pomar_id ?? ''),
      data_colheita: '',
      quantidade_kg: '',
      variedade: '',
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (lote: LoteColheita) => {
    setEditando(lote);
    setFormulario({
      pomar_id: lote.pomar_id,
      data_colheita: lote.data_colheita,
      quantidade_kg: String(lote.quantidade_kg),
      variedade: lote.variedade,
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload: Record<string, unknown> = {
      pomar_id: formulario.pomar_id,
      data_colheita: formulario.data_colheita,
      quantidade_kg: Number(formulario.quantidade_kg),
    };
    if (formulario.variedade.trim()) {
      payload.variedade = formulario.variedade.trim();
    }
    try {
      if (editando) {
        await apiPut<LoteColheita>(`/lotes/${editando.id}`, payload);
        toast.success('Lote atualizado', 'Lote de colheita salvo com sucesso.');
      } else {
        await apiPost<LoteColheita>('/lotes', payload);
        toast.success('Lote cadastrado', 'Lote de colheita criado com sucesso.');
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
      await apiDelete(`/lotes/${excluindo.id}`);
      toast.success('Lote excluído', 'Lote removido com sucesso.');
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<LoteColheita>[] = [
    {
      key: 'data_colheita',
      header: 'Colheita',
      sortable: true,
      render: (lote) => formatDate(lote.data_colheita),
    },
    {
      key: 'variedade',
      header: 'Variedade',
      sortable: true,
      render: (lote) => (
        <div>
          <span className="font-medium text-gray-900">{lote.variedade}</span>
          <span className="block text-xs text-gray-500">{lote.fazenda_nome ?? '—'}</span>
        </div>
      ),
    },
    {
      key: 'quantidade_kg',
      header: 'Quantidade',
      align: 'right',
      sortable: true,
      render: (lote) => formatKg(lote.quantidade_kg),
    },
    {
      key: 'status_qualidade',
      header: 'Qualidade',
      render: (lote) => (
        <StatusBadge
          value={lote.status_qualidade}
          label={formatEnumLabel(lote.status_qualidade)}
        />
      ),
    },
    {
      key: 'quantidade_embalada_kg',
      header: 'Embalado',
      align: 'right',
      render: (lote) => formatKg(lote.quantidade_embalada_kg ?? 0),
    },
    {
      key: 'quantidade_disponivel_kg',
      header: 'Disponível',
      align: 'right',
      render: (lote) => formatKg(lote.quantidade_disponivel_kg ?? 0),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (lote) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(lote)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(lote)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Lotes de colheita"
        description="Quantidades colhidas por pomar e o status de qualidade derivado das inspeções."
        actions={<Button onClick={abrirNovo}>Novo lote</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="lg:col-span-2">
            <Input
              value={busca}
              onChange={(evento) => setBusca(evento.target.value)}
              placeholder="Buscar por pomar ou variedade…"
              aria-label="Buscar lotes"
            />
          </div>
          <Select
            value={String(listagem.filtros.fazenda_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('fazenda_id', evento.target.value)}
            aria-label="Filtrar por fazenda"
          >
            <option value="">Todas as fazendas</option>
            {fazendas.itens.map((fazenda) => (
              <option key={fazenda.id} value={fazenda.id}>
                {fazenda.nome}
              </option>
            ))}
          </Select>
          <Select
            value={String(listagem.filtros.pomar_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('pomar_id', evento.target.value)}
            aria-label="Filtrar por pomar"
          >
            <option value="">Todos os pomares</option>
            {pomares.itens.map((pomar) => (
              <option key={pomar.id} value={pomar.id}>
                {pomar.variedade} — {pomar.fazenda_nome ?? 'Sem fazenda'}
              </option>
            ))}
          </Select>
          <Select
            value={String(listagem.filtros.status_qualidade ?? '')}
            onChange={(evento) => listagem.definirFiltro('status_qualidade', evento.target.value)}
            aria-label="Filtrar por status de qualidade"
          >
            <option value="">Todos os status</option>
            <option value="APROVADO">Aprovado</option>
            <option value="REPROVADO">Reprovado</option>
            <option value="NAO_INSPECIONADO">Não inspecionado</option>
          </Select>
          <div className="flex items-center gap-2">
            <Input
              type="date"
              value={String(listagem.filtros.data_inicio ?? '')}
              onChange={(evento) => listagem.definirFiltro('data_inicio', evento.target.value)}
              aria-label="Colheita a partir de"
            />
            <Input
              type="date"
              value={String(listagem.filtros.data_fim ?? '')}
              onChange={(evento) => listagem.definirFiltro('data_fim', evento.target.value)}
              aria-label="Colheita até"
            />
          </div>
          <Button
            variant="secondary"
            onClick={() => {
              setBusca('');
              listagem.limparFiltros();
            }}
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
            rowKey={(lote) => lote.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="🧺"
                title="Nenhum lote encontrado"
                description="Registre a colheita para iniciar o controle de qualidade."
                action={<Button onClick={abrirNovo}>Novo lote</Button>}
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
        title={editando ? 'Editar lote' : 'Novo lote de colheita'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-lote">
              {editando ? 'Salvar alterações' : 'Cadastrar lote'}
            </Button>
          </>
        }
      >
        <form
          id="form-lote"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <FormField label="Pomar" htmlFor="pomar_id" required error={erros.pomar_id}>
            <Select
              id="pomar_id"
              value={formulario.pomar_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, pomar_id: evento.target.value }))
              }
              invalid={Boolean(erros.pomar_id)}
              required
            >
              <option value="">Selecione o pomar…</option>
              {pomares.itens.map((pomar) => (
                <option key={pomar.id} value={pomar.id}>
                  {pomar.variedade} — {pomar.fazenda_nome ?? 'Sem fazenda'}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField
            label="Data da colheita"
            htmlFor="data_colheita"
            required
            error={erros.data_colheita}
          >
            <Input
              id="data_colheita"
              type="date"
              value={formulario.data_colheita}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, data_colheita: evento.target.value }))
              }
              invalid={Boolean(erros.data_colheita)}
              required
            />
          </FormField>
          <FormField
            label="Quantidade colhida (kg)"
            htmlFor="quantidade_kg"
            required
            error={erros.quantidade_kg}
          >
            <Input
              id="quantidade_kg"
              type="number"
              step="0.01"
              min="0"
              value={formulario.quantidade_kg}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, quantidade_kg: evento.target.value }))
              }
              invalid={Boolean(erros.quantidade_kg)}
              required
            />
          </FormField>
          <FormField
            label="Variedade"
            htmlFor="variedade"
            error={erros.variedade}
            hint="Opcional.Quando vazia, herda a variedade do pomar."
          >
            <Input
              id="variedade"
              value={formulario.variedade}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, variedade: evento.target.value }))
              }
              invalid={Boolean(erros.variedade)}
              maxLength={50}
              list="variedades"
            />
            <datalist id="variedades">
              {Array.from(
                new Set<string>(pomares.itens.map((pomar) => pomar.variedade)),
              ).map((variedade) => (
                <option key={variedade} value={variedade} />
              ))}
            </datalist>
          </FormField>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir lote"
        message="Excluir o lote de colheita? A exclusão só é permitida quando não há inspeções ou embalagens vinculadas."
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
