'use client';

import { useEffect, useState } from 'react';
import { ApiError, apiDelete, apiPost, apiPut, mensagemDeErro } from '@/lib/api';
import { formatDate, formatEnumLabel, safeUrl } from '@/lib/format';
import type { DocumentoExportacao, Embarque } from '@/lib/types';
import { useListagem } from '@/hooks/useListagem';
import { useOpcoes } from '@/hooks/useOpcoes';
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
  embarque_id: string;
  tipo: string;
  numero: string;
  data_emissao: string;
  data_validade: string;
  arquivo_url: string;
}

const FORMULARIO_VAZIO: Formulario = {
  embarque_id: '',
  tipo: 'CERTIFICADO_FITOSSANITARIO',
  numero: '',
  data_emissao: '',
  data_validade: '',
  arquivo_url: '',
};

export default function DocumentosPage() {
  const toast = useToast();
  const listagem = useListagem<DocumentoExportacao>('/documentos');
  const embarques = useOpcoes<Embarque>('/embarques');

  const [modalAberto, setModalAberto] = useState(false);
  const [editando, setEditando] = useState<DocumentoExportacao | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_VAZIO);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  const [excluindo, setExcluindo] = useState<DocumentoExportacao | null>(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);

  useEffect(() => {
    if (!editando) {
      setFormulario((atual) => ({ ...atual, embarque_id: String(listagem.filtros.embarque_id ?? '') }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listagem.filtros.embarque_id]);

  const abrirNovo = () => {
    setEditando(null);
    setFormulario({
      ...FORMULARIO_VAZIO,
      embarque_id: String(listagem.filtros.embarque_id ?? ''),
    });
    setErros({});
    setModalAberto(true);
  };

  const abrirEdicao = (documento: DocumentoExportacao) => {
    setEditando(documento);
    setFormulario({
      embarque_id: documento.embarque_id,
      tipo: documento.tipo,
      numero: documento.numero,
      data_emissao: documento.data_emissao,
      data_validade: documento.data_validade ?? '',
      arquivo_url: documento.arquivo_url ?? '',
    });
    setErros({});
    setModalAberto(true);
  };

  const salvar = async () => {
    setSalvando(true);
    setErros({});
    const payload: Record<string, unknown> = {
      embarque_id: formulario.embarque_id,
      tipo: formulario.tipo,
      numero: formulario.numero,
      data_emissao: formulario.data_emissao,
    };
    if (formulario.data_validade) payload.data_validade = formulario.data_validade;
    if (formulario.arquivo_url) payload.arquivo_url = formulario.arquivo_url;

    try {
      if (editando) {
        await apiPut<DocumentoExportacao>(`/documentos/${editando.id}`, payload);
        toast.success('Documento atualizado', 'Documento salvo com sucesso.');
      } else {
        await apiPost<DocumentoExportacao>('/documentos', payload);
        toast.success('Documento registrado', `Documento "${formulario.numero}" criado.`);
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
      await apiDelete(`/documentos/${excluindo.id}`);
      toast.success('Documento excluído', 'Documento removido com sucesso.');
      setExcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível excluir', mensagemDeErro(capturado));
    } finally {
      setExcluindoLoading(false);
    }
  };

  const nomeDoEmbarque = (embarqueId: string) => {
    const embarque = embarques.itens.find((item) => item.id === embarqueId);
    if (!embarque) {
      return embarqueId.slice(0, 8);
    }
    return `${formatDate(embarque.data_saida)} • ${embarque.transportadora}`;
  };

  // A documentacao de uma carga despachada e imutavel: a API recusa criar,
  // editar ou excluir documentos de embarques que ja sairam (409). Quando o
  // embarque nao esta na lista carregada, a acao fica bloqueada (fail-closed).
  const embarqueEmPreparacao = (embarqueId: string) => {
    const embarque = embarques.itens.find((item) => item.id === embarqueId);
    return embarque?.status === 'PREPARACAO';
  };

  const embarquesEditaveis = embarques.itens.filter((embarque) => embarque.status === 'PREPARACAO');

  const colunas: Column<DocumentoExportacao>[] = [
    {
      key: 'numero',
      header: 'Número',
      sortable: true,
      render: (documento) => (
        <span className="font-medium text-gray-900">{documento.numero}</span>
      ),
    },
    {
      key: 'tipo',
      header: 'Tipo',
      sortable: true,
      render: (documento) => (
        <Badge tone="info">{formatEnumLabel(documento.tipo)}</Badge>
      ),
    },
    {
      key: 'embarque_id',
      header: 'Embarque',
      render: (documento) => nomeDoEmbarque(documento.embarque_id),
    },
    {
      key: 'data_emissao',
      header: 'Emissão',
      sortable: true,
      render: (documento) => formatDate(documento.data_emissao),
    },
    {
      key: 'data_validade',
      header: 'Validade',
      render: (documento) => formatDate(documento.data_validade),
    },
    {
      key: 'arquivo_url',
      header: 'Arquivo',
      render: (documento) => {
        const url = safeUrl(documento.arquivo_url);
        return url ? (
          <a
            href={url}
            target="_blank"
            rel="noreferrer noopener"
            className="text-primary-700 hover:underline"
          >
            Abrir
          </a>
        ) : (
          '—'
        );
      },
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (documento) => (
        <div className="flex justify-end gap-2">
          {embarqueEmPreparacao(documento.embarque_id) ? (
            <>
              <Button variant="secondary" size="sm" onClick={() => abrirEdicao(documento)}>
                Editar
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setExcluindo(documento)}>
                Excluir
              </Button>
            </>
          ) : (
            <span className="text-xs text-gray-500">Carga despachada</span>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Documentos de exportação"
        description="Certificados, invoices e notas fiscais vinculados aos embarques."
        actions={<Button onClick={abrirNovo}>Novo documento</Button>}
      />

      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-gray-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-3">
          <Select
            value={String(listagem.filtros.embarque_id ?? '')}
            onChange={(evento) => listagem.definirFiltro('embarque_id', evento.target.value)}
            aria-label="Filtrar por embarque"
          >
            <option value="">Todos os embarques</option>
            {embarques.itens.map((embarque) => (
              <option key={embarque.id} value={embarque.id}>
                {formatDate(embarque.data_saida)} — {embarque.transportadora}
              </option>
            ))}
          </Select>
          <Select
            value={String(listagem.filtros.tipo ?? '')}
            onChange={(evento) => listagem.definirFiltro('tipo', evento.target.value)}
            aria-label="Filtrar por tipo"
          >
            <option value="">Todos os tipos</option>
            <option value="CERTIFICADO_FITOSSANITARIO">Certificado fitossanitário</option>
            <option value="INVOICE">Invoice</option>
            <option value="NOTA_FISCAL">Nota fiscal</option>
          </Select>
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
            rowKey={(documento) => documento.id}
            loading={listagem.carregando}
            sortKey={listagem.sort}
            sortOrder={listagem.order}
            onSort={listagem.definirOrdenacao}
            emptyState={
              <EmptyState
                icon="📑"
                title="Nenhum documento encontrado"
                description="Registre os documentos exigidos para cada embarque."
                action={<Button onClick={abrirNovo}>Novo documento</Button>}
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
        title={editando ? 'Editar documento' : 'Novo documento'}
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-documento">
              {editando ? 'Salvar alterações' : 'Cadastrar documento'}
            </Button>
          </>
        }
      >
        <form
          id="form-documento"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
        >
          <FormField label="Embarque" htmlFor="embarque_id" required error={erros.embarque_id}>
            <Select
              id="embarque_id"
              value={formulario.embarque_id}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, embarque_id: evento.target.value }))
              }
              invalid={Boolean(erros.embarque_id)}
              required
            >
              <option value="">Selecione o embarque…</option>
              {embarquesEditaveis.map((embarque) => (
                <option key={embarque.id} value={embarque.id}>
                  {formatDate(embarque.data_saida)} — {embarque.transportadora}
                </option>
              ))}
            </Select>
          </FormField>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField label="Tipo" htmlFor="tipo" required error={erros.tipo}>
              <Select
                id="tipo"
                value={formulario.tipo}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, tipo: evento.target.value }))
                }
                invalid={Boolean(erros.tipo)}
                required
              >
                <option value="CERTIFICADO_FITOSSANITARIO">Certificado fitossanitário</option>
                <option value="INVOICE">Invoice</option>
                <option value="NOTA_FISCAL">Nota fiscal</option>
              </Select>
            </FormField>
            <FormField label="Número" htmlFor="numero" required error={erros.numero}>
              <Input
                id="numero"
                value={formulario.numero}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, numero: evento.target.value }))
                }
                invalid={Boolean(erros.numero)}
                maxLength={100}
                required
              />
            </FormField>
            <FormField
              label="Data de emissão"
              htmlFor="data_emissao"
              required
              error={erros.data_emissao}
            >
              <Input
                id="data_emissao"
                type="date"
                value={formulario.data_emissao}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, data_emissao: evento.target.value }))
                }
                invalid={Boolean(erros.data_emissao)}
                required
              />
            </FormField>
            <FormField
              label="Data de validade"
              htmlFor="data_validade"
              error={erros.data_validade}
              hint="Deve ser igual ou posterior à emissão."
            >
              <Input
                id="data_validade"
                type="date"
                value={formulario.data_validade}
                onChange={(evento) =>
                  setFormulario((atual) => ({ ...atual, data_validade: evento.target.value }))
                }
                invalid={Boolean(erros.data_validade)}
              />
            </FormField>
          </div>
          <FormField label="URL do arquivo" htmlFor="arquivo_url" error={erros.arquivo_url}>
            <Input
              id="arquivo_url"
              type="url"
              value={formulario.arquivo_url}
              onChange={(evento) =>
                setFormulario((atual) => ({ ...atual, arquivo_url: evento.target.value }))
              }
              invalid={Boolean(erros.arquivo_url)}
              placeholder="https://…"
            />
          </FormField>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(excluindo)}
        title="Excluir documento"
        message={`Excluir o documento "${excluindo?.numero}"?`}
        confirmLabel="Excluir"
        destructive
        loading={excluindoLoading}
        onCancel={() => setExcluindo(null)}
        onConfirm={() => void confirmarExclusao()}
      />
    </div>
  );
}
