'use client';

/**
 * Gestao de usuarios da organizacao ativa.
 *
 * Endpoints consumidos:
 * - `GET    /api/usuarios` (lista paginada, busca e filtro de ativo)
 * - `GET    /api/usuarios/papeis` (catalogo de papeis)
 * - `POST   /api/usuarios` (criacao)
 * - `PUT    /api/usuarios/<id>` (edicao)
 * - `DELETE /api/usuarios/<id>` (desativacao)
 * - `PUT    /api/usuarios/<id>/senha` (definicao de senha)
 * - `GET    /api/usuarios/<id>/fazendas` (vinculos)
 * - `POST   /api/usuarios/<id>/fazendas` (vinculo)
 * - `DELETE /api/usuarios/<id>/fazendas/<fazenda_id>` (desvinculo)
 */

import { useCallback, useEffect, useState } from 'react';
import { ApiError, apiDelete, apiGet, apiListar, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import type { Fazenda, Papel, Usuario, VinculoFazenda } from '@/lib/types';
import { useDebounce, useListagem } from '@/hooks/useListagem';
import { useAuth } from '@/hooks/useAuth';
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

interface FormularioUsuario {
  nome: string;
  email: string;
  senha: string;
  papel: string;
  ativo: boolean;
}

const FORMULARIO_VAZIO: FormularioUsuario = {
  nome: '',
  email: '',
  senha: '',
  papel: 'FUNCIONARIO',
  ativo: true,
};

/** Papeis de organizacao (vinculo principal do usuario). */
const PAPEIS_ORGANIZACAO = ['ADMIN_ORGANIZACAO', 'GERENTE', 'FUNCIONARIO'];
/** Papeis de fazenda (vinculos secundarios). */
const PAPEIS_FAZENDA = ['GERENTE_FAZENDA', 'OPERADOR', 'INSPETOR'];

export default function UsuariosAdminPage() {
  const toast = useToast();
  const { pode } = useAuth();
  const podeGerenciar = pode('usuarios:gerenciar');

  const [busca, setBusca] = useState('');
  const buscaDebounced = useDebounce(busca);
  const [ativo, setAtivo] = useState('');

  const listagem = useListagem<Usuario>('/usuarios', { q: buscaDebounced });

  const [papeis, setPapeis] = useState<Papel[]>([]);
  const [papeisErro, setPapeisErro] = useState<string | null>(null);

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<Usuario | null>(null);
  const [formulario, setFormulario] = useState<FormularioUsuario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);

  const [excluindo, setExcluindo] = useState<Usuario | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  const [senhaModal, setSenhaModal] = useState<Usuario | null>(null);
  const [novaSenha, setNovaSenha] = useState('');
  const [senhaErro, setSenhaErro] = useState<string | null>(null);
  const [senhaSalvando, setSenhaSalvando] = useState(false);

  const [vinculosModal, setVinculosModal] = useState<Usuario | null>(null);
  const [vinculos, setVinculos] = useState<VinculoFazenda[]>([]);
  const [vinculosCarregando, setVinculosCarregando] = useState(false);
  const [vinculosErro, setVinculosErro] = useState<string | null>(null);
  const [fazendas, setFazendas] = useState<Fazenda[]>([]);
  const [fazendaSelecionada, setFazendaSelecionada] = useState('');
  const [papelFazenda, setPapelFazenda] = useState('OPERADOR');
  const [vinculando, setVinculando] = useState(false);
  const [desvinculando, setDesvinculando] = useState<string | null>(null);

  useEffect(() => {
    listagem.definirFiltro('q', buscaDebounced);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buscaDebounced]);

  useEffect(() => {
    listagem.definirFiltro('ativo', ativo);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ativo]);

  useEffect(() => {
    let cancelado = false;
    const carregar = async () => {
      try {
        const resposta = await apiGet<Papel[]>('/usuarios/papeis');
        if (!cancelado) {
          setPapeis(resposta.data ?? []);
          setPapeisErro(null);
        }
      } catch (capturado) {
        if (!cancelado) {
          setPapeis([]);
          setPapeisErro(mensagemDeErro(capturado));
        }
      }
    };
    void carregar();
    return () => {
      cancelado = true;
    };
  }, []);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario(FORMULARIO_VAZIO);
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (usuario: Usuario) => {
    setEditando(usuario);
    setFormulario({
      nome: usuario.nome,
      email: usuario.email,
      senha: '',
      papel: usuario.papel ?? 'FUNCIONARIO',
      ativo: usuario.ativo,
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    const campos: Record<string, string> = {};
    if (!formulario.nome.trim()) {
      campos.nome = 'Informe o nome.';
    }
    if (!formulario.email.trim()) {
      campos.email = 'Informe o e-mail.';
    }
    if (!editando) {
      if (!formulario.senha) {
        campos.senha = 'Informe a senha inicial.';
      } else if (formulario.senha.length < 8) {
        campos.senha = 'A senha deve ter ao menos 8 caracteres.';
      }
    }
    if (!formulario.papel) {
      campos.papel = 'Selecione o papel.';
    }
    if (Object.keys(campos).length > 0) {
      setErros(campos);
      return;
    }

    setSalvando(true);
    setErros({});
    try {
      if (editando) {
        await apiPut<Usuario>(`/usuarios/${editando.id}`, {
          nome: formulario.nome.trim(),
          email: formulario.email.trim(),
          papel: formulario.papel,
          ativo: formulario.ativo,
        });
        toast.success('Usuário atualizado', `Os dados de "${formulario.nome}" foram salvos.`);
      } else {
        await apiPost<Usuario>('/usuarios', {
          nome: formulario.nome.trim(),
          email: formulario.email.trim(),
          senha: formulario.senha,
          papel: formulario.papel,
        });
        toast.success('Usuário cadastrado', `"${formulario.nome}" foi criado com sucesso.`);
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
      await apiDelete(`/usuarios/${excluindo.id}`);
      toast.success('Usuário desativado', `"${excluindo.nome}" não acessa mais o sistema.`);
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível desativar', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const salvarSenha = async () => {
    if (!senhaModal) {
      return;
    }
    if (novaSenha.length < 8) {
      setSenhaErro('A senha deve ter ao menos 8 caracteres.');
      return;
    }
    setSenhaSalvando(true);
    setSenhaErro(null);
    try {
      await apiPut(`/usuarios/${senhaModal.id}/senha`, { senha: novaSenha });
      toast.success('Senha redefinida', `A senha de "${senhaModal.nome}" foi atualizada.`);
      setSenhaModal(null);
      setNovaSenha('');
      await listagem.recarregar();
    } catch (capturado) {
      setSenhaErro(mensagemDeErro(capturado));
    } finally {
      setSenhaSalvando(false);
    }
  };

  const carregarVinculos = useCallback(async (usuario: Usuario) => {
    setVinculosModal(usuario);
    setVinculos([]);
    setVinculosErro(null);
    setVinculosCarregando(true);
    setFazendaSelecionada('');
    try {
      const [vinculosResposta, fazendasResposta] = await Promise.all([
        apiGet<VinculoFazenda[]>(`/usuarios/${usuario.id}/fazendas`),
        apiListarFazendas(),
      ]);
      setVinculos(vinculosResposta.data ?? []);
      setFazendas(fazendasResposta);
    } catch (capturado) {
      setVinculosErro(mensagemDeErro(capturado));
    } finally {
      setVinculosCarregando(false);
    }
  }, []);

  const vincularFazenda = async () => {
    if (!vinculosModal || !fazendaSelecionada) {
      return;
    }
    setVinculando(true);
    try {
      await apiPost<VinculoFazenda>(`/usuarios/${vinculosModal.id}/fazendas`, {
        fazenda_id: fazendaSelecionada,
        papel: papelFazenda,
      });
      toast.success('Vínculo criado', 'O usuário foi vinculado à fazenda.');
      await carregarVinculos(vinculosModal);
    } catch (capturado) {
      toast.error('Não foi possível vincular', mensagemDeErro(capturado));
    } finally {
      setVinculando(false);
    }
  };

  const desvincularFazenda = async (fazendaId: string) => {
    if (!vinculosModal) {
      return;
    }
    setDesvinculando(fazendaId);
    try {
      await apiDelete(`/usuarios/${vinculosModal.id}/fazendas/${fazendaId}`);
      toast.success('Vínculo removido', 'O acesso à fazenda foi revogado.');
      await carregarVinculos(vinculosModal);
    } catch (capturado) {
      toast.error('Não foi possível desvincular', mensagemDeErro(capturado));
    } finally {
      setDesvinculando(null);
    }
  };

  const colunas: Column<Usuario>[] = [
    {
      key: 'nome',
      header: 'Nome',
      render: (usuario) => (
        <div>
          <span className="font-medium text-gray-900">{usuario.nome}</span>
          {usuario.eh_admin_plataforma ? (
            <span className="ml-2 text-[11px] font-medium text-primary-700">
              Plataforma
            </span>
          ) : null}
          <span className="block text-xs text-gray-500">{usuario.email}</span>
        </div>
      ),
    },
    {
      key: 'papel_nome',
      header: 'Papel',
      render: (usuario) => (
        <div>
          <span className="text-gray-700">{usuario.papel_nome ?? '—'}</span>
          <span className="block font-mono text-[11px] text-gray-500">{usuario.papel ?? '—'}</span>
        </div>
      ),
    },
    {
      key: 'fazendas',
      header: 'Fazendas',
      render: (usuario) =>
        usuario.escopo_total_fazendas ? (
          <Badge tone="info">Todas</Badge>
        ) : usuario.fazendas.length > 0 ? (
          <span className="text-xs text-gray-700">
            {usuario.fazendas.map((vinculo) => vinculo.fazenda_nome).join(', ')}
          </span>
        ) : (
          <span className="text-xs text-gray-500">Sem vínculo</span>
        ),
    },
    {
      key: 'ultimo_login_em',
      header: 'Último acesso',
      render: (usuario) => formatDateTime(usuario.ultimo_login_em),
    },
    {
      key: 'ativo',
      header: 'Situação',
      render: (usuario) => (
        <Badge tone={usuario.ativo ? 'success' : 'neutral'}>
          {usuario.ativo ? 'Ativo' : 'Inativo'}
        </Badge>
      ),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (usuario) => (
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void carregarVinculos(usuario)}
          >
            Fazendas
          </Button>
          {podeGerenciar ? (
            <>
              <Button variant="secondary" size="sm" onClick={() => abrirEdicao(usuario)}>
                Editar
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSenhaModal(usuario);
                  setNovaSenha('');
                  setSenhaErro(null);
                }}
              >
                Senha
              </Button>
              {usuario.ativo ? (
                <Button variant="ghost" size="sm" onClick={() => setExcluindo(usuario)}>
                  Desativar
                </Button>
              ) : null}
            </>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Usuários"
        description="Usuários vinculados à organização ativa, seus papéis e vínculos de fazenda."
        actions={
          podeGerenciar ? (
            <Button onClick={abrirNovo}>Novo usuário</Button>
          ) : (
            <Badge tone="neutral">Somente leitura</Badge>
          )
        }
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-gray-100 px-4 py-3 sm:flex-row sm:items-center">
          <div className="flex-1">
            <label htmlFor="busca-usuario" className="sr-only">
              Buscar usuários
            </label>
            <Input
              id="busca-usuario"
              value={busca}
              onChange={(evento) => setBusca(evento.target.value)}
              placeholder="Buscar por nome ou e-mail…"
            />
          </div>
          <div className="sm:w-48">
            <label htmlFor="filtro-ativo" className="sr-only">
              Filtrar por situação
            </label>
            <Select
              id="filtro-ativo"
              value={ativo}
              onChange={(evento) => setAtivo(evento.target.value)}
              placeholder="Todos"
            >
              <option value="true">Somente ativos</option>
              <option value="false">Somente inativos</option>
            </Select>
          </div>
          <Button
            variant="secondary"
            onClick={() => {
              setBusca('');
              setAtivo('');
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
            rowKey={(usuario) => usuario.id}
            loading={listagem.carregando}
            emptyState={
              <EmptyState
                icon="👥"
                title="Nenhum usuário encontrado"
                description="Ajuste os filtros ou cadastre um novo usuário para a organização."
                action={podeGerenciar ? <Button onClick={abrirNovo}>Novo usuário</Button> : undefined}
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

      {/* ---------------------------------------------------------------- */}
      {/* Criacao / edicao                                                  */}
      {/* ---------------------------------------------------------------- */}
      <Modal
        open={modalAberto}
        title={editando ? 'Editar usuário' : 'Novo usuário'}
        description={
          editando
            ? 'Atualize os dados do usuário e o papel na organização.'
            : 'O usuário será vinculado à organização ativa com o papel informado.'
        }
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-usuario">
              {editando ? 'Salvar alterações' : 'Cadastrar usuário'}
            </Button>
          </>
        }
      >
        <form
          id="form-usuario"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
          noValidate
        >
          <FormField label="Nome" htmlFor="usuario-nome" required error={erros.nome}>
            <Input
              id="usuario-nome"
              value={formulario.nome}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, nome: evento.target.value }))
              }
              invalid={Boolean(erros.nome)}
              maxLength={150}
              required
            />
          </FormField>

          <FormField label="E-mail" htmlFor="usuario-email" required error={erros.email}>
            <Input
              id="usuario-email"
              type="email"
              value={formulario.email}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, email: evento.target.value }))
              }
              invalid={Boolean(erros.email)}
              maxLength={255}
              required
            />
          </FormField>

          {!editando ? (
            <FormField
              label="Senha inicial"
              htmlFor="usuario-senha"
              required
              error={erros.senha}
              hint="O usuário será obrigado a trocá-la no primeiro acesso."
            >
              <Input
                id="usuario-senha"
                type="password"
                autoComplete="new-password"
                value={formulario.senha}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, senha: evento.target.value }))
                }
                invalid={Boolean(erros.senha)}
                required
              />
            </FormField>
          ) : null}

          <FormField label="Papel na organização" htmlFor="usuario-papel" required error={erros.papel}>
            <Select
              id="usuario-papel"
              value={formulario.papel}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, papel: evento.target.value }))
              }
              invalid={Boolean(erros.papel)}
              required
            >
              {PAPEIS_ORGANIZACAO.map((codigo) => {
                const papel = papeis.find((item) => item.codigo === codigo);
                return (
                  <option key={codigo} value={codigo}>
                    {papel?.nome ?? codigo}
                  </option>
                );
              })}
            </Select>
          </FormField>

          {editando ? (
            <FormField label="Situação" htmlFor="usuario-ativo">
              <Select
                id="usuario-ativo"
                value={formulario.ativo ? 'true' : 'false'}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, ativo: evento.target.value === 'true' }))
                }
              >
                <option value="true">Ativo</option>
                <option value="false">Inativo</option>
              </Select>
            </FormField>
          ) : null}

          {papeisErro ? (
            <p className="text-xs text-amber-700">
              Catálogo de papéis indisponível: {papeisErro}
            </p>
          ) : null}
        </form>
      </Modal>

      {/* ---------------------------------------------------------------- */}
      {/* Definir senha                                                     */}
      {/* ---------------------------------------------------------------- */}
      <Modal
        open={Boolean(senhaModal)}
        title="Definir senha"
        description={
          senhaModal
            ? `Define uma nova senha para "${senhaModal.nome}".`
            : 'Define uma nova senha para o usuário.'
        }
        onClose={() => setSenhaModal(null)}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setSenhaModal(null)} disabled={senhaSalvando}>
              Cancelar
            </Button>
            <Button
              onClick={() => void salvarSenha()}
              loading={senhaSalvando}
              type="submit"
              form="form-senha-usuario"
            >
              Salvar senha
            </Button>
          </>
        }
      >
        <form
          id="form-senha-usuario"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvarSenha();
          }}
          className="space-y-4"
          noValidate
        >
          {senhaErro ? (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
            >
              {senhaErro}
            </div>
          ) : null}
          <FormField label="Nova senha" htmlFor="nova-senha-usuario" required>
            <Input
              id="nova-senha-usuario"
              type="password"
              autoComplete="new-password"
              value={novaSenha}
              onChange={(evento) => setNovaSenha(evento.target.value)}
              minLength={8}
              required
            />
          </FormField>
        </form>
      </Modal>

      {/* ---------------------------------------------------------------- */}
      {/* Vinculos de fazenda                                               */}
      {/* ---------------------------------------------------------------- */}
      <Modal
        open={Boolean(vinculosModal)}
        title="Vínculos de fazenda"
        description={
          vinculosModal
            ? `Fazendas acessíveis por "${vinculosModal.nome}" nesta organização.`
            : 'Fazendas acessíveis pelo usuário nesta organização.'
        }
        onClose={() => setVinculosModal(null)}
        footer={
          <Button variant="secondary" onClick={() => setVinculosModal(null)}>
            Fechar
          </Button>
        }
      >
        {vinculosErro ? (
          <ErrorState message={vinculosErro} />
        ) : vinculosCarregando ? (
          <p className="py-6 text-center text-sm text-gray-500">Carregando vínculos…</p>
        ) : (
          <div className="space-y-5">
            {vinculos.length === 0 ? (
              <p className="rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-600">
                Nenhuma fazenda vinculada.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100 rounded-lg border border-gray-200">
                {vinculos.map((vinculo) => (
                  <li
                    key={vinculo.id}
                    className="flex items-center justify-between gap-3 px-4 py-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-gray-900">
                        {vinculo.fazenda_nome}
                      </p>
                      <p className="text-xs text-gray-500">{vinculo.papel}</p>
                    </div>
                    {podeGerenciar ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        loading={desvinculando === vinculo.fazenda_id}
                        onClick={() => void desvincularFazenda(vinculo.fazenda_id)}
                      >
                        Remover
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}

            {podeGerenciar ? (
              <div className="space-y-3 rounded-lg border border-gray-200 bg-gray-50 p-4">
                <h3 className="text-sm font-semibold text-gray-900">Vincular fazenda</h3>
                <FormField label="Fazenda" htmlFor="vinculo-fazenda">
                  <Select
                    id="vinculo-fazenda"
                    value={fazendaSelecionada}
                    onChange={(evento) => setFazendaSelecionada(evento.target.value)}
                    placeholder="Selecione a fazenda"
                  >
                    {fazendas.map((fazenda) => (
                      <option key={fazenda.id} value={fazenda.id}>
                        {fazenda.nome}
                      </option>
                    ))}
                  </Select>
                </FormField>
                <FormField label="Papel na fazenda" htmlFor="vinculo-papel">
                  <Select
                    id="vinculo-papel"
                    value={papelFazenda}
                    onChange={(evento) => setPapelFazenda(evento.target.value)}
                  >
                    {PAPEIS_FAZENDA.map((codigo) => (
                      <option key={codigo} value={codigo}>
                        {codigo}
                      </option>
                    ))}
                  </Select>
                </FormField>
                <Button
                  onClick={() => void vincularFazenda()}
                  loading={vinculando}
                  disabled={!fazendaSelecionada}
                >
                  Vincular
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Desativar usuário"
        message={`O usuário "${excluindo?.nome}" perderá o acesso ao sistema. Deseja continuar?`}
        confirmLabel="Desativar"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}

/** Carrega as fazendas da organizacao ativa (para o vinculo). */
async function apiListarFazendas(): Promise<Fazenda[]> {
  const resposta = await apiListar<Fazenda>('/fazendas', { per_page: 100 });
  return resposta.data ?? [];
}
