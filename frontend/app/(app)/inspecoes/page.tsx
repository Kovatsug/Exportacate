'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatDate, formatEnumLabel, formatPercent } from '@/lib/format';
import type { Funcionario, InspecaoQualidade, LoteColheita } from '@/lib/types';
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
  lote_id: string;
  inspetor_id: string;
  classificacao: string;
  percentual_defeitos: string;
  resultado: string;
  data_inspecao: string;
  observacoes: string;
}

const FORMULARIO_VAZIO: Formulario = {
  lote_id: '',
  inspetor_id: '',
  classificacao: '',
  percentual_defeitos: '0',
  resultado: 'APROVADO',
  data_inspecao: '',
  observacoes: '',
};

export default function InspecoesPage() {
  const toast = useToast();
  const listagem = useListagem<InspecaoQualidade>('/inspecoes');
  const lotes = useOpcoes<LoteColheita>('/lotes');
  const funcionarios = useOpcoes<Funcionario>('/funcionarios', { cargo: 'INSPECTOR' });

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<InspecaoQualidade | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<InspecaoQualidade | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  useEffect(() => {
    if (!editando) {
      setFormulario((atual) => ({ ...atual, lote_id: String(listagem.filtros.lote_id ?? '') }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listagem.filtros.lote_id]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      ...FORMULARIO_VAZIO,
      lote_id: String(listagem.filtros.lote_id ?? ''),
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (inspecao: InspecaoQualidade) => {
    setEditando(inspecao);
    setFormulario({
      lote_id: inspecao.lote_id,
      inspetor_id: inspecao.inspetor_id,
      classificacao: inspecao.classificacao,
      percentual_defeitos: String(inspecao.percentual_defeitos),
      resultado: inspecao.resultado,
      data_inspecao: inspecao.data_inspecao,
      observacoes: inspecao.observacoes ?? '',
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload = {
      lote_id: formulario.lote_id,
      inspetor_id: formulario.inspetor_id,
      classificacao: formulario.classificacao,
      percentual_defeitos: Number(formulario.percentual_defeitos),
      resultado: formulario.resultado,
      data_inspecao: formulario.data_inspecao,
      observacoes: formulario.observacoes.trim() ? formulario.observacoes.trim() : null,
    };
    try {
      if (editando) {
        await apiPut<InspecaoQualidade>(`/inspecoes/${editando.id}`, payload);
        toast.success('Inspeção atualizada', 'Inspeção salva com sucesso.');
      } else {
        await apiPost<InspecaoQualidade>('/inspecoes', payload);
        toast.success('Inspeção registrada', 'Resultado da inspeção salvo com sucesso.');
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
      await apiDelete(`/inspecoes/${excluindo.id}`);
      toast.success('Inspeção excluída', 'Registro removido com sucesso.');
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<InspecaoQualidade>[] = [
    {
      key: 'data_inspecao',
      header: 'Data',
      sortable: true,
      render: (inspecao) => formatDate(inspecao.data_inspecao),
    },
    {
      key: 'classificacao',
      header: 'Classificação',
      sortable: true,
      render: (inspecao) => (
        <div>
          <span className="font-medium text-gray-900">{inspecao.classificacao}</span>
          {inspecao.observacoes ? (
            <span className="block max-w-xs truncate text-xs text-gray-500">
              {inspecao.observacoes}
            </span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'inspetor_nome',
      header: 'Inspetor',
      render: (inspecao) => inspecao.inspetor_nome ?? '—',
    },
    {
      key: 'percentual_defeitos',
      header: 'Defeitos',
      align: 'right',
      sortable: true,
      render: (inspecao) => formatPercent(inspecao.percentual_defeitos),
    },
    {
      key: 'resultado',
      header: 'Resultado',
      sortable: true,
      render: (inspecao) => (
        <StatusBadge value={inspecao.resultado} label={formatEnumLabel(inspecao.resultado)} />
      ),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (inspecao) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(inspecao)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(inspecao)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Inspeções de qualidade"
        description="Resultado da inspeção de cada lote. O status do lote é derivado da inspeção mais recente."
        actions={<Button onClick={abrirNovo}>Nova inspeção</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
          <Select
            value={String(listagem.filtros.resultado ?? '')}
            onChange={(evento) => listagem.definirFiltro('resultado', evento.target.value)}
            aria-label="Filtrar por resultado"
          >
            <option value="">Todos os resultados</option>
            <option value="APROVADO">Aprovado</option>
            <option value="REPROVADO">Reprovado</option>
          </Select>
          <Select
            value={String(listagem.filtros.lote_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('lote_id', evento.target.value)}
            aria-label="Filtrar por lote"
          >
            <option value="">Todos os lotes</option>
            {lotes.itens.map((lote) => (
              <option key={lote.id} value={lote.id}>
                {formatDate(lote.data_colheita)} — {lote.variedade}
              </option>
            ))}
          </Select>
          <Select
            value={String(listagem.filtros.inspetor_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('inspetor_id', evento.target.value)}
            aria-label="Filtrar por inspetor"
          >
            <option value="">Todos os inspetores</option>
            {funcionarios.itens.map((funcionario) => (
              <option key={funcionario.id} value={funcionario.id}>
                {funcionario.nome}
              </option>
            ))}
          </Select>
          <div className="flex items-center gap-2">
            <Input
              type="date"
              value={String(listagem.filtros.data_inicio ?? '')}
              onChange={(evento) => listagem.definirFiltro('data_inicio', evento.target.value)}
              aria-label="Inspeção a partir de"
            />
            <Input
              type="date"
              value={String(listagem.filtros.data_fim ?? '')}
              onChange={(evento) => listagem.definirFiltro('data_fim', evento.target.value)}
              aria-label="Inspeção até"
            />
          </div>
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
            rowKey={(inspecao) => inspecao.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="🔍"
                title="Nenhuma inspeção registrada"
                description="Registre a inspeção de qualidade dos lotes colhidos."
                action={<Button onClick={abrirNovo}>Nova inspeção</Button>}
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
        title={editando ? 'Editar inspeção' : 'Nova inspeção'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-inspecao">
              {editando ? 'Salvar alterações' : 'Registrar inspeção'}
            </Button>
          </>
        }
      >
        <form
          id="form-inspecao"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <FormField label="Lote" htmlFor="lote_id" required error={erros.lote_id}>
            <Select
              id="lote_id"
              value={formulario.lote_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, lote_id: evento.target.value }))
              }
              invalid={Boolean(erros.lote_id)}
              required
            >
              <option value="">Selecione o lote…</option>
              {lotes.itens.map((lote) => (
                <option key={lote.id} value={lote.id}>
                  {formatDate(lote.data_colheita)} — {lote.variedade}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Inspetor" htmlFor="inspetor_id" required error={erros.inspetor_id}>
            <Select
              id="inspetor_id"
              value={formulario.inspetor_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, inspetor_id: evento.target.value }))
              }
              invalid={Boolean(erros.inspetor_id)}
              required
            >
              <option value="">Selecione o inspetor…</option>
              {funcionarios.itens.map((funcionario) => (
                <option key={funcionario.id} value={funcionario.id}>
                  {funcionario.nome}
                </option>
              ))}
            </Select>
          </FormField>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField
              label="Classificação"
              htmlFor="classificacao"
              required
              error={erros.classificacao}
            >
              <Input
                id="classificacao"
                value={formulario.classificacao}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, classificacao: evento.target.value }))
                }
                invalid={Boolean(erros.classificacao)}
                maxLength={100}
                placeholder="Ex.: Extra"
                required
              />
            </FormField>
            <FormField
              label="Percentual de defeitos"
              htmlFor="percentual_defeitos"
              required
              error={erros.percentual_defeitos}
            >
              <Input
                id="percentual_defeitos"
                type="number"
                step="0.01"
                min="0"
                max="100"
                value={formulario.percentual_defeitos}
                onChange={(evento) =>
                  setFormulario((atual) => ({
                    ...atual,
                    percentual_defeitos: evento.target.value,
                  }))
                }
                invalid={Boolean(erros.percentual_defeitos)}
                required
              />
            </FormField>
            <FormField label="Resultado" htmlFor="resultado" required error={erros.resultado}>
              <Select
                id="resultado"
                value={formulario.resultado}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, resultado: evento.target.value }))
                }
                invalid={Boolean(erros.resultado)}
                required
              >
                <option value="APROVADO">Aprovado</option>
                <option value="REPROVADO">Reprovado</option>
              </Select>
            </FormField>
            <FormField
              label="Data da inspeção"
              htmlFor="data_inspecao"
              required
              error={erros.data_inspecao}
            >
              <Input
                id="data_inspecao"
                type="date"
                value={formulario.data_inspecao}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, data_inspecao: evento.target.value }))
                }
                invalid={Boolean(erros.data_inspecao)}
                required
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
              maxLength={2000}
              placeholder="Observações da inspeção (opcional)"
            />
          </FormField>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir inspeção"
        message="Excluir este registro de inspeção? O status do lote será recalculado."
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
