'use client';

/**
 * Atribuicoes de inspecao ("quem deve inspecionar este lote?").
 *
 * Consome `GET /api/atribuicoes` (paginado e filtrado no backend) e aciona
 * o ciclo de vida da tarefa:
 *
 * - `POST /api/atribuicoes`               -> cria a atribuicao;
 * - `POST /api/atribuicoes/{id}/concluir` -> conclui (vinculando a inspecao);
 * - `POST /api/atribuicoes/{id}/cancelar` -> cancela.
 *
 * Cada acao aparece **apenas** para quem tem a permissao correspondente
 * (`inspecoes:atribuir`, `atribuicoes:concluir`). A autorizacao definitiva
 * continua no backend.
 */

import { useCallback, useEffect, useState } from 'react';
import { ApiError, apiGet, apiListar, apiPost, mensagemDeErro } from '@/lib/api';
import { formatDate, formatDateTime } from '@/lib/format';
import type {
  AtribuicaoInspecao,
  InspecaoQualidade,
  LoteColheita,
  ResponsavelAtribuicao,
} from '@/lib/types';
import { useListagem } from '@/hooks/useListagem';
import { useAuth } from '@/hooks/useAuth';
import { Badge, type BadgeTone } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Column, DataTable } from '@/components/ui/DataTable';
import { FormField, Input, Select, Textarea } from '@/components/ui/Form';
import { Modal } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Pagination } from '@/components/ui/Pagination';
import { EmptyState, ErrorState } from '@/components/ui/States';
import { useToast } from '@/components/ui/Toast';

const STATUS: { valor: string; rotulo: string; tom: BadgeTone }[] = [
  { valor: 'PENDENTE', rotulo: 'Pendente', tom: 'warning' },
  { valor: 'CONCLUIDA', rotulo: 'Concluída', tom: 'success' },
  { valor: 'CANCELADA', rotulo: 'Cancelada', tom: 'danger' },
];

function tomStatus(status: string): BadgeTone {
  return STATUS.find((item) => item.valor === status)?.tom ?? 'neutral';
}

function rotuloStatus(status: string): string {
  return STATUS.find((item) => item.valor === status)?.rotulo ?? status;
}

function idCurto(valor: string | null | undefined): string {
  if (!valor) {
    return '—';
  }
  return valor.length > 8 ? `${valor.slice(0, 8)}…` : valor;
}

function rotuloLote(lote: LoteColheita): string {
  const partes = [lote.variedade, `${lote.quantidade_kg} kg`, `colheita ${formatDate(lote.data_colheita)}`];
  if (lote.fazenda_nome) {
    partes.unshift(lote.fazenda_nome);
  }
  return partes.filter(Boolean).join(' · ');
}

export default function AtribuicoesPage() {
  const toast = useToast();
  const { pode, usuario } = useAuth();
  const podeAtribuir = pode('inspecoes:atribuir');
  const podeConcluir = pode('atribuicoes:concluir');

  const listagem = useListagem<AtribuicaoInspecao>('/atribuicoes');
  const [status, setStatus] = useState('');

  const [modalAberto, setModalAberto] = useState(false);
  const [salvando, setSalvando] = useState(false);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [loteId, setLoteId] = useState('');
  const [responsavelId, setResponsavelId] = useState('');
  const [prazo, setPrazo] = useState('');
  const [observacoes, setObservacoes] = useState('');

  const [lotes, setLotes] = useState<LoteColheita[]>([]);
  const [responsaveis, setResponsaveis] = useState<ResponsavelAtribuicao[]>([]);
  const [opcoesCarregando, setOpcoesCarregando] = useState(false);
  const [opcoesErro, setOpcoesErro] = useState<string | null>(null);

  const [concluindo, setConcluindo] = useState<AtribuicaoInspecao | null>(null);
  const [inspecoes, setInspecoes] = useState<InspecaoQualidade[]>([]);
  const [inspecaoId, setInspecaoId] = useState('');
  const [concluindoLoading, setConcluindoLoading] = useState(false);

  const [cancelando, setCancelando] = useState<AtribuicaoInspecao | null>(null);
  const [motivo, setMotivo] = useState('');
  const [cancelandoLoading, setCancelandoLoading] = useState(false);

  useEffect(() => {
    listagem.definirFiltro('status', status);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  /** Carrega os lotes elegiveis (para escolher o lote da atribuicao). */
  const carregarLotes = useCallback(async () => {
    try {
      const resposta = await apiListar<LoteColheita>('/lotes', { per_page: 100 });
      setLotes(resposta.data ?? []);
    } catch (capturado) {
      setOpcoesErro(mensagemDeErro(capturado));
    }
  }, []);

  /** Carrega os responsaveis elegiveis (filtrados pela fazenda do lote). */
  const carregarResponsaveis = useCallback(async (loteSelecionado: string) => {
    if (!loteSelecionado) {
      setResponsaveis([]);
      return;
    }
    try {
      const resposta = await apiGet<ResponsavelAtribuicao[]>('/atribuicoes/responsaveis', {
        lote_id: loteSelecionado,
      });
      setResponsaveis(resposta.data ?? []);
    } catch (capturado) {
      setResponsaveis([]);
      setOpcoesErro(mensagemDeErro(capturado));
    }
  }, []);

  const abrirNovo = async () => {
    setErros({});
    setLoteId('');
    setResponsavelId('');
    setPrazo('');
    setObservacoes('');
    setOpcoesErro(null);
    setModalAberto(true);
    setOpcoesCarregando(true);
    await Promise.all([carregarLotes(), carregarResponsaveis('')]);
    setOpcoesCarregando(false);
  };

  const trocarLote = (valor: string) => {
    setLoteId(valor);
    setResponsavelId('');
    void carregarResponsaveis(valor);
  };

  const salvar = async () => {
    const campos: Record<string, string> = {};
    if (!loteId) {
      campos.lote_id = 'Selecione o lote.';
    }
    if (!responsavelId) {
      campos.responsavel_id = 'Selecione o responsável.';
    }
    if (Object.keys(campos).length > 0) {
      setErros(campos);
      return;
    }

    setSalvando(true);
    setErros({});
    try {
      await apiPost<AtribuicaoInspecao>('/atribuicoes', {
        lote_id: loteId,
        responsavel_id: responsavelId,
        ...(prazo ? { prazo } : {}),
        ...(observacoes.trim() ? { observacoes: observacoes.trim() } : {}),
      });
      toast.success('Atribuição criada', 'O responsável foi notificado da tarefa.');
      setModalAberto(false);
      await listagem.recarregar();
    } catch (capturado) {
      if (capturado instanceof ApiError && capturado.details) {
        setErros(capturado.details);
      }
      toast.error('Não foi possível criar a atribuição', mensagemDeErro(capturado));
    } finally {
      setSalvando(false);
    }
  };

  const abrirConclusao = async (atribuicao: AtribuicaoInspecao) => {
    setConcluindo(atribuicao);
    setInspecaoId('');
    setInspecoes([]);
    try {
      const resposta = await apiListar<InspecaoQualidade>('/inspecoes', {
        lote_id: atribuicao.lote_id,
        per_page: 50,
      });
      setInspecoes(resposta.data ?? []);
    } catch {
      // Sem inspecoes registradas: a atribuicao pode ser concluida sem vinculo.
      setInspecoes([]);
    }
  };

  const confirmarConclusao = async () => {
    if (!concluindo) {
      return;
    }
    setConcluindoLoading(true);
    try {
      await apiPost(`/atribuicoes/${concluindo.id}/concluir`, {
        ...(inspecaoId ? { inspecao_id: inspecaoId } : {}),
      });
      toast.success('Atribuição concluída', 'A tarefa foi marcada como concluída.');
      setConcluindo(null);
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível concluir', mensagemDeErro(capturado));
    } finally {
      setConcluindoLoading(false);
    }
  };

  const confirmarCancelamento = async () => {
    if (!cancelando) {
      return;
    }
    setCancelandoLoading(true);
    try {
      await apiPost(`/atribuicoes/${cancelando.id}/cancelar`, {
        ...(motivo.trim() ? { motivo: motivo.trim() } : {}),
      });
      toast.success('Atribuição cancelada', 'O responsável não precisa mais realizar a tarefa.');
      setCancelando(null);
      setMotivo('');
      await listagem.recarregar();
    } catch (capturado) {
      toast.error('Não foi possível cancelar', mensagemDeErro(capturado));
    } finally {
      setCancelandoLoading(false);
    }
  };

  const colunas: Column<AtribuicaoInspecao>[] = [
    {
      key: 'lote_id',
      header: 'Lote',
      render: (atribuicao) => (
        <span className="font-mono text-xs text-gray-600" title={atribuicao.lote_id}>
          {idCurto(atribuicao.lote_id)}
        </span>
      ),
    },
    {
      key: 'responsavel_nome',
      header: 'Responsável',
      render: (atribuicao) => (
        <span className="font-medium text-gray-900">
          {atribuicao.responsavel_nome ?? 'Não informado'}
        </span>
      ),
    },
    {
      key: 'atribuida_por_nome',
      header: 'Atribuída por',
      render: (atribuicao) => atribuicao.atribuida_por_nome ?? '—',
    },
    {
      key: 'status',
      header: 'Status',
      render: (atribuicao) => (
        <Badge tone={tomStatus(atribuicao.status)}>{rotuloStatus(atribuicao.status)}</Badge>
      ),
    },
    {
      key: 'prazo',
      header: 'Prazo',
      render: (atribuicao) => formatDate(atribuicao.prazo),
    },
    {
      key: 'conclusao_em',
      header: 'Conclusão',
      render: (atribuicao) => formatDateTime(atribuicao.conclusao_em),
    },
    {
      key: 'observacoes',
      header: 'Observações',
      render: (atribuicao) => (
        <span className="text-xs text-gray-600">{atribuicao.observacoes ?? '—'}</span>
      ),
    },
    {
      key: 'acoes',
      header: 'Ações',
      align: 'right',
      render: (atribuicao) => {
        if (atribuicao.status !== 'PENDENTE') {
          return <span className="text-xs text-gray-400">—</span>;
        }
        // Somente o responsavel (ou quem tem `inspecoes:gerenciar`) conclui.
        const souResponsavel = atribuicao.responsavel_id === usuario?.id;
        return (
          <div className="flex flex-wrap justify-end gap-2">
            {podeConcluir || souResponsavel ? (
              <Button variant="secondary" size="sm" onClick={() => void abrirConclusao(atribuicao)}>
                Concluir
              </Button>
            ) : null}
            {podeAtribuir ? (
              <Button variant="ghost" size="sm" onClick={() => setCancelando(atribuicao)}>
                Cancelar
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
        title="Atribuições"
        description="Tarefas de inspeção pendentes e concluídas da organização ativa."
        actions={
          podeAtribuir ? (
            <Button onClick={() => void abrirNovo()}>Nova atribuição</Button>
          ) : (
            <Badge tone="neutral">Somente leitura</Badge>
          )
        }
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-gray-100 px-4 py-3 sm:flex-row sm:items-center">
          <div className="sm:w-64">
            <label htmlFor="filtro-status" className="sr-only">
              Filtrar por status
            </label>
            <Select
              id="filtro-status"
              value={status}
              onChange={(evento) => setStatus(evento.target.value)}
              placeholder="Todos os status"
            >
              {STATUS.map((item) => (
                <option key={item.valor} value={item.valor}>
                  {item.rotulo}
                </option>
              ))}
            </Select>
          </div>
          <Button
            variant="secondary"
            onClick={() => {
              setStatus('');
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
            rowKey={(atribuicao) => atribuicao.id}
            loading={listagem.carregando}
            emptyState={
              <EmptyState
                icon="🗂️"
                title="Nenhuma atribuição encontrada"
                description="As atribuições de inspeção da organização ativa aparecerão aqui."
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
      {/* Nova atribuicao                                                  */}
      {/* ---------------------------------------------------------------- */}
      <Modal
        open={modalAberto}
        title="Nova atribuição"
        description="Define quem deve inspecionar o lote e até quando."
        onClose={() => setModalAberto(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalAberto(false)} disabled={salvando}>
              Cancelar
            </Button>
            <Button onClick={() => void salvar()} loading={salvando} type="submit" form="form-atribuicao">
              Atribuir
            </Button>
          </>
        }
      >
        <form
          id="form-atribuicao"
          onSubmit={(evento) => {
            evento.preventDefault();
            void salvar();
          }}
          className="space-y-4"
          noValidate
        >
          <FormField label="Lote" htmlFor="atribuicao-lote" required error={erros.lote_id}>
            <Select
              id="atribuicao-lote"
              value={loteId}
              onChange={(evento) => trocarLote(evento.target.value)}
              invalid={Boolean(erros.lote_id)}
              placeholder={opcoesCarregando ? 'Carregando…' : 'Selecione o lote'}
              disabled={opcoesCarregando}
              required
            >
              {lotes.map((lote) => (
                <option key={lote.id} value={lote.id}>
                  {rotuloLote(lote)}
                </option>
              ))}
            </Select>
          </FormField>

          <FormField
            label="Responsável"
            htmlFor="atribuicao-responsavel"
            required
            error={erros.responsavel_id}
            hint="Apenas usuários com acesso à fazenda do lote são elegíveis."
          >
            <Select
              id="atribuicao-responsavel"
              value={responsavelId}
              onChange={(evento) => setResponsavelId(evento.target.value)}
              invalid={Boolean(erros.responsavel_id)}
              placeholder={loteId ? 'Selecione o responsável' : 'Escolha um lote primeiro'}
              disabled={!loteId}
              required
            >
              {responsaveis.map((responsavel) => (
                <option key={responsavel.id} value={responsavel.id}>
                  {responsavel.nome} — {responsavel.papel}
                </option>
              ))}
            </Select>
          </FormField>

          <FormField label="Prazo" htmlFor="atribuicao-prazo" error={erros.prazo}>
            <Input
              id="atribuicao-prazo"
              type="date"
              value={prazo}
              onChange={(evento) => setPrazo(evento.target.value)}
              invalid={Boolean(erros.prazo)}
            />
          </FormField>

          <FormField label="Observações" htmlFor="atribuicao-observacoes" error={erros.observacoes}>
            <Textarea
              id="atribuicao-observacoes"
              value={observacoes}
              onChange={(evento) => setObservacoes(evento.target.value)}
              invalid={Boolean(erros.observacoes)}
              placeholder="Orientações para o responsável (opcional)"
            />
          </FormField>

          {opcoesErro ? <p className="text-xs text-amber-700">{opcoesErro}</p> : null}
        </form>
      </Modal>

      {/* ---------------------------------------------------------------- */}
      {/* Conclusao                                                         */}
      {/* ---------------------------------------------------------------- */}
      <Modal
        open={Boolean(concluindo)}
        title="Concluir atribuição"
        description={
          concluindo
            ? 'Opcionalmente, vincule a inspeção de qualidade já registrada para este lote.'
            : 'Concluir a atribuição.'
        }
        onClose={() => setConcluindo(null)}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConcluindo(null)} disabled={concluindoLoading}>
              Cancelar
            </Button>
            <Button
              onClick={() => void confirmarConclusao()}
              loading={concluindoLoading}
              type="submit"
              form="form-concluir"
            >
              Concluir
            </Button>
          </>
        }
      >
        <form
          id="form-concluir"
          onSubmit={(evento) => {
            evento.preventDefault();
            void confirmarConclusao();
          }}
          className="space-y-4"
          noValidate
        >
          <FormField
            label="Inspeção vinculada"
            htmlFor="atribuicao-inspecao"
            hint="Deixe em branco quando a inspeção ainda não foi registrada."
          >
            <Select
              id="atribuicao-inspecao"
              value={inspecaoId}
              onChange={(evento) => setInspecaoId(evento.target.value)}
              placeholder="Sem vínculo"
            >
              {inspecoes.map((inspecao) => (
                <option key={inspecao.id} value={inspecao.id}>
                  {formatDate(inspecao.data_inspecao)} — {inspecao.resultado}
                </option>
              ))}
            </Select>
          </FormField>
        </form>
      </Modal>

      {/* ---------------------------------------------------------------- */}
      {/* Cancelamento                                                     */}
      {/* ---------------------------------------------------------------- */}
      <Modal
        open={Boolean(cancelando)}
        title="Cancelar atribuição"
        description="A tarefa deixa de ser exigida do responsável."
        onClose={() => setCancelando(null)}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelando(null)} disabled={cancelandoLoading}>
              Voltar
            </Button>
            <Button
              variant="danger"
              onClick={() => void confirmarCancelamento()}
              loading={cancelandoLoading}
              type="submit"
              form="form-cancelar"
            >
              Cancelar atribuição
            </Button>
          </>
        }
      >
        <form
          id="form-cancelar"
          onSubmit={(evento) => {
            evento.preventDefault();
            void confirmarCancelamento();
          }}
          className="space-y-4"
          noValidate
        >
          <FormField label="Motivo" htmlFor="atribuicao-motivo">
            <Textarea
              id="atribuicao-motivo"
              value={motivo}
              onChange={(evento) => setMotivo(evento.target.value)}
              placeholder="Opcional"
            />
          </FormField>
        </form>
      </Modal>
    </div>
  );
}
