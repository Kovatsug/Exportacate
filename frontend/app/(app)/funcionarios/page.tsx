'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatEnumLabel } from '@/lib/format';
import type { Funcionario } from '@/lib/types';
import { useDebounce, useListagem } from '@/hooks/useListagem';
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

interface Formulario {
  nome: string;
  cargo: string;
  email: string;
  telefone: string;
}

const FORMULARIO_VAZIO: Formulario = {
  nome: '',
  cargo: 'OUTRO',
  email: '',
  telefone: '',
};

export default function FuncionariosPage() {
  const toast = useToast();
  const [busca, setBusca] = useState('');
  const buscaDebounced = useDebounce(busca);

  const listagem = useListagem<Funcionario>('/funcionarios', { q: buscaDebounced });

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Funcionario | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<Funcionario | null>(null);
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

  const abrirEdicao = (funcionario: Funcionario) => {
    setEditando(funcionario);
    setFormulario({
      nome: funcionario.nome,
      cargo: funcionario.cargo,
      email: funcionario.email ?? '',
      telefone: funcionario.telefone ?? '',
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload: Record<string, unknown> = {
      nome: formulario.nome,
      cargo: formulario.cargo,
    };
    if (formulario.email) payload.email = formulario.email;
    if (formulario.telefone) payload.telefone = formulario.telefone;

    try {
      if (editando) {
        await apiPut<Funcionario>(`/funcionarios/${editando.id}`, payload);
        toast.success('Funcionário atualizado', 'Dados atualizados com sucesso.');
      } else {
        await apiPost<Funcionario>('/funcionarios', payload);
        toast.success('Funcionário cadastrado', `"${formulario.nome}" foi cadastrado.`);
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
      await apiDelete(`/funcionarios/${excluindo.id}`);
      toast.success('Funcionário excluído', `"${excluindo.nome}" foi removido.`);
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const colunas: Column<Funcionario>[] = [
    {
      key: 'nome',
      header: 'Nome',
      sortable: true,
      render: (funcionario) => (
        <div>
          <span className="font-medium text-gray-900">{funcionario.nome}</span>
          {funcionario.email ? (
            <span className="block text-xs text-gray-500">{funcionario.email}</span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'cargo',
      header: 'Cargo',
      sortable: true,
      render: (funcionario) => (
        <Badge tone={funcionario.cargo === 'OUTRO' ? 'neutral' : 'purple'}>
          {formatEnumLabel(funcionario.cargo)}
        </Badge>
      ),
    },
    {
      key: 'telefone',
      header: 'Telefone',
      render: (funcionario) => funcionario.telefone ?? '—',
    },
    {
      key: 'inspecoes_count',
      header: 'Inspeções',
      align: 'right',
      render: (funcionario) => String(funcionario.inspecoes_count ?? 0),
    },
    {
      key: 'embarques_count',
      header: 'Embarques',
      align: 'right',
      render: (funcionario) => String(funcionario.embarques_count ?? 0),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (funcionario) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={() => abrirEdicao(funcionario)}>
            Editar
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setExcluindo(funcionario)}>
            Excluir
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Funcionários"
        description="Responsáveis por inspeções de qualidade e embarques."
        actions={<Button onClick={abrirNovo}>Novo funcionário</Button>}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-gray-100 px-4 py-3 sm:flex-row sm:items-center">
          <div className="flex-1">
            <Input
              value={busca}
              onChange={(evento) => setBusca(evento.target.value)}
              placeholder="Buscar por nome…"
              aria-label="Buscar funcionários"
            />
          </div>
          <Select
            value={String(listagem.filtros.cargo ?? '')}
            onChange={(evento) => listagem.definirFiltro('cargo', evento.target.value)}
            aria-label="Filtrar por cargo"
            className="sm:w-64"
          >
            <option value="">Todos os cargos</option>
            <option value="INSPECTOR">Inspetor</option>
            <option value="RESPONSAVEL_EMBARQUE">Responsável por embarque</option>
            <option value="OUTRO">Outro</option>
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
            rowKey={(funcionario) => funcionario.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="👥"
                title="Nenhum funcionário encontrado"
                description="Cadastre inspetores e responsáveis por embarque."
                action={<Button onClick={abrirNovo}>Novo funcionário</Button>}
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
        title={editando ? 'Editar funcionário' : 'Novo funcionário'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-funcionario">
              {editando ? 'Salvar alterações' : 'Cadastrar funcionário'}
            </Button>
          </>
        }
      >
        <form
          id="form-funcionario"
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
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField label="Cargo" htmlFor="cargo" required error={erros.cargo}>
              <Select
                id="cargo"
                value={formulario.cargo}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, cargo: evento.target.value }))
                }
                invalid={Boolean(erros.cargo)}
                required
              >
                <option value="INSPECTOR">Inspetor</option>
                <option value="RESPONSAVEL_EMBARQUE">Responsável por embarque</option>
                <option value="OUTRO">Outro</option>
              </Select>
            </FormField>
            <FormField label="Telefone" htmlFor="telefone" error={erros.telefone}>
              <Input
                id="telefone"
                value={formulario.telefone}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, telefone: evento.target.value }))
                }
                invalid={Boolean(erros.telefone)}
                maxLength={50}
              />
            </FormField>
          </div>
          <FormField label="E-mail" htmlFor="email" error={erros.email}>
            <Input
              id="email"
              type="email"
              value={formulario.email}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, email: evento.target.value }))
              }
              invalid={Boolean(erros.email)}
              maxLength={150}
            />
          </FormField>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir funcionário"
        message={`Excluir "${excluindo?.nome}"? A exclusão só é permitida quando não há inspeções ou embarques vinculados.`}
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
