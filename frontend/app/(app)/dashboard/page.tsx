'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { apiGet, mensagemDeErro } from '@/lib/api';
import { useAuth } from '@/hooks/useAuth';
import {
  formatCurrency,
  formatDate,
  formatEnumLabel,
  formatKg,
  formatNumber,
  formatPercent,
} from '@/lib/format';
import type {
  DashboardEmbarques,
  DashboardPagamentos,
  DashboardPedido,
  DashboardProducao,
  DashboardResumo,
} from '@/lib/types';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Card, CardContent, CardHeader, StatCard } from '@/components/ui/Card';
import { ErrorState, Loading } from '@/components/ui/States';
import { PageHeader } from '@/components/ui/PageHeader';

export default function DashboardPage() {
  // Os indicadores sao **por tenant**: a troca de organizacao precisa
  // recarregar os dados (senao a tela mostraria o tenant anterior).
  const { organizacaoAtiva } = useAuth();
  const organizacaoId = organizacaoAtiva?.id ?? '';

  const [resumo, setResumo] = useState<DashboardResumo | null>(null);
  const [producao, setProducao] = useState<DashboardProducao[]>([]);
  const [pedidos, setPedidos] = useState<DashboardPedido[]>([]);
  const [embarques, setEmbarques] = useState<DashboardEmbarques | null>(null);
  const [pagamentos, setPagamentos] = useState<DashboardPagamentos | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setCarregando(true);
    setErro(null);
    try {
      const [resumoResposta, producaoResposta, pedidosResposta, embarquesResposta, pagamentosResposta] =
        await Promise.all([
          apiGet<DashboardResumo>('/dashboard/resumo'),
          apiGet<DashboardProducao[]>('/dashboard/producao'),
          apiGet<DashboardPedido[]>('/dashboard/pedidos'),
          apiGet<DashboardEmbarques>('/dashboard/embarques'),
          apiGet<DashboardPagamentos>('/dashboard/pagamentos'),
        ]);
      setResumo(resumoResposta.data);
      setProducao(producaoResposta.data ?? []);
      setPedidos(pedidosResposta.data ?? []);
      setEmbarques(embarquesResposta.data ?? null);
      setPagamentos(pagamentosResposta.data ?? null);
    } catch (capturado) {
      setErro(mensagemDeErro(capturado));
    } finally {
      setCarregando(false);
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar, organizacaoId]);

  if (carregando && !resumo) {
    return <Loading label="Carregando indicadores…" />;
  }

  if (erro && !resumo) {
    return (
      <Card>
        <ErrorState message={erro} onRetry={() => void carregar()} />
      </Card>
    );
  }

  const producaoResumo = resumo?.producao;
  const pedidosResumo = resumo?.pedidos;
  const embarquesResumo = resumo?.embarques;
  const pagamentosResumo = resumo?.pagamentos;

  const pedidosEmAberto = pedidos
    .filter((pedido) => pedido.situacao !== 'ATENDIDO')
    .sort((a, b) => a.dias_para_prazo - b.dias_para_prazo);
  const pagamentosEmAberto = (pagamentos?.pagamentos ?? [])
    .filter((pagamento) => pagamento.status !== 'PAGO')
    .sort((a, b) => b.dias_atraso - a.dias_atraso);
  const embarquesAtivos = (embarques?.embarques ?? []).filter(
    (embarque) => embarque.status === 'PREPARACAO' || embarque.status === 'EM_TRANSITO',
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Indicadores do ciclo exportador calculados sobre os dados reais do banco."
        actions={
          <button
            type="button"
            onClick={() => void carregar()}
            className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 shadow-sm transition-colors hover:bg-gray-50"
          >
            Atualizar
          </button>
        }
      />

      {erro ? (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {erro}
        </div>
      ) : null}

      <section aria-label="Produção">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="Quantidade colhida"
            value={formatKg(producaoResumo?.quantidade_colhida_kg)}
            hint={`${formatNumber(producaoResumo?.total_lotes)} lote(s) colhido(s)`}
          />
          <StatCard
            label="Quantidade aprovada"
            value={formatKg(producaoResumo?.quantidade_aprovada_kg)}
            tone="success"
            hint={`${formatNumber(producaoResumo?.lotes_aprovados)} lote(s) aprovado(s)`}
          />
          <StatCard
            label="Quantidade embalada"
            value={formatKg(resumo?.embalagem.quantidade_embalada_kg)}
            tone="info"
            hint={`${formatKg(resumo?.embalagem.quantidade_disponivel_kg)} disponível(is)`}
          />
          <StatCard
            label="Lotes reprovados"
            value={formatNumber(producaoResumo?.lotes_reprovados)}
            tone={producaoResumo?.lotes_reprovados ? 'danger' : 'default'}
            hint="Reprovados na inspeção de qualidade"
          />
        </div>
      </section>

      <section aria-label="Comercial e logística">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="Pedidos"
            value={formatNumber(pedidosResumo?.total)}
            hint={`${formatNumber(pedidosResumo?.em_andamento)} em andamento`}
          />
          <StatCard
            label="Valor em pedidos"
            value={formatCurrency(pedidosResumo?.valor_total_usd)}
            tone="success"
            hint={`${formatNumber(pedidosResumo?.atendidos)} pedido(s) atendido(s)`}
          />
          <StatCard
            label="Embarques"
            value={formatNumber(embarquesResumo?.total)}
            tone="info"
            hint={`${formatNumber(embarquesResumo?.pendentes)} pendente(s) • ${formatNumber(
              embarquesResumo?.em_transito,
            )} em trânsito`}
          />
          <StatCard
            label="Valor pendente"
            value={formatCurrency(pagamentosResumo?.valor_pendente_usd)}
            tone={pagamentosResumo?.atrasados ? 'danger' : 'warning'}
            hint={`${formatNumber(pagamentosResumo?.atrasados)} pagamento(s) atrasado(s)`}
          />
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Produção por fazenda"
            description="Quantidades colhidas e aprovadas por fazenda"
            actions={
              <Link
                href="/lotes"
                className="text-sm font-medium text-primary-700 hover:underline"
              >
                Ver lotes
              </Link>
            }
          />
          <CardContent className="p-0">
            {producao.length === 0 ? (
              <p className="px-5 py-8 text-center text-sm text-gray-500">
                Nenhuma produção registrada.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-gray-200 text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-4 py-2.5 text-left text-xs font-semibold uppercase text-gray-600">
                        Fazenda
                      </th>
                      <th className="px-4 py-2.5 text-right text-xs font-semibold uppercase text-gray-600">
                        Lotes
                      </th>
                      <th className="px-4 py-2.5 text-right text-xs font-semibold uppercase text-gray-600">
                        Colhido
                      </th>
                      <th className="px-4 py-2.5 text-right text-xs font-semibold uppercase text-gray-600">
                        Embalado
                      </th>
                      <th className="px-4 py-2.5 text-right text-xs font-semibold uppercase text-gray-600">
                        Aprovação
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {producao.map((item) => {
                      const aprovacao =
                        item.total_lotes > 0 ? (item.lotes_aprovados / item.total_lotes) * 100 : 0;
                      return (
                        <tr key={item.fazenda_id} className="hover:bg-gray-50/80">
                          <td className="px-4 py-3 font-medium text-gray-800">
                            {item.fazenda_nome}
                            <span className="block text-xs text-gray-500">
                              {formatNumber(item.total_pomares)} pomar(es)
                            </span>
                          </td>
                          <td className="px-4 py-3 text-right text-gray-700">
                            {formatNumber(item.total_lotes)}
                          </td>
                          <td className="px-4 py-3 text-right text-gray-700">
                            {formatKg(item.quantidade_colhida_kg)}
                          </td>
                          <td className="px-4 py-3 text-right text-gray-700">
                            {formatKg(item.quantidade_embalada_kg)}
                          </td>
                          <td className="px-4 py-3 text-right">
                            <Badge
                              tone={
                                item.lotes_reprovados > 0
                                  ? 'warning'
                                  : item.lotes_aprovados > 0
                                    ? 'success'
                                    : 'neutral'
                              }
                            >
                              {formatPercent(aprovacao)}
                            </Badge>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader
            title="Embarques ativos"
            description="Embarques em preparação ou em trânsito"
            actions={
              <Link
                href="/embarques"
                className="text-sm font-medium text-primary-700 hover:underline"
              >
                Ver embarques
              </Link>
            }
          />
          <CardContent className="p-0">
            {embarquesAtivos.length === 0 ? (
              <p className="px-5 py-8 text-center text-sm text-gray-500">
                Nenhum embarque ativo no momento.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {embarquesAtivos.slice(0, 6).map((embarque) => (
                  <li key={embarque.embarque_id} className="px-5 py-3">
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-gray-800">
                          {embarque.transportadora}
                          {embarque.navio_rota ? ` · ${embarque.navio_rota}` : ''}
                        </p>
                        <p className="text-xs text-gray-500">
                          Saída: {formatDate(embarque.data_saida)} •{' '}
                          {formatKg(embarque.peso_total_kg)} •{' '}
                          {formatNumber(embarque.documentos_count)} documento(s)
                        </p>
                      </div>
                      <StatusBadge value={embarque.status} label={formatEnumLabel(embarque.status)} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader
            title="Pedidos em aberto"
            description="Pedidos ainda não totalmente atendidos"
            actions={
              <Link
                href="/pedidos"
                className="text-sm font-medium text-primary-700 hover:underline"
              >
                Ver pedidos
              </Link>
            }
          />
          <CardContent className="p-0">
            {pedidosEmAberto.length === 0 ? (
              <p className="px-5 py-8 text-center text-sm text-gray-500">
                Todos os pedidos estão atendidos.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {pedidosEmAberto.slice(0, 6).map((pedido) => (
                  <li key={pedido.pedido_id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-gray-800">
                        {pedido.cliente_nome ?? 'Cliente não informado'}
                      </p>
                      <p className="text-xs text-gray-500">
                        Saldo {formatKg(pedido.saldo_kg)} • Prazo {formatDate(pedido.prazo_entrega)}
                      </p>
                    </div>
                    <Badge tone={pedido.dias_para_prazo < 0 ? 'danger' : 'warning'}>
                      {pedido.dias_para_prazo < 0
                        ? `${Math.abs(pedido.dias_para_prazo)} dia(s) em atraso`
                        : `${pedido.dias_para_prazo} dia(s) restantes`}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader
            title="Pagamentos pendentes"
            description="Pagamentos em aberto ou atrasados"
            actions={
              <Link
                href="/pagamentos"
                className="text-sm font-medium text-primary-700 hover:underline"
              >
                Ver pagamentos
              </Link>
            }
          />
          <CardContent className="p-0">
            {pagamentosEmAberto.length === 0 ? (
              <p className="px-5 py-8 text-center text-sm text-gray-500">
                Não há pagamentos em aberto.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {pagamentosEmAberto.slice(0, 6).map((pagamento) => (
                  <li key={pagamento.pagamento_id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-gray-800">
                        {pagamento.cliente_nome ?? 'Pedido sem cliente'}
                      </p>
                      <p className="text-xs text-gray-500">
                        {formatCurrency(pagamento.valor)} • Vencimento{' '}
                        {formatDate(pagamento.data_vencimento)}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {pagamento.atrasado ? (
                        <StatusBadge value="ATRASADO" label="Atrasado" />
                      ) : null}
                      <StatusBadge value={pagamento.status} label={formatEnumLabel(pagamento.status)} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
