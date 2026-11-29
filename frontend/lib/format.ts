/** Formatadores pt-BR usados nas telas do Exportacate. */

const NUMERO = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
const NUMERO_INTEIRO = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const MOEDA = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'USD' });
const MOEDA_PRECISA = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 4,
  maximumFractionDigits: 4,
});
const PERCENTUAL = new Intl.NumberFormat('pt-BR', {
  style: 'percent',
  maximumFractionDigits: 2,
});

export function formatKg(valor: number | string | null | undefined): string {
  const numero = Number(valor ?? 0);
  if (!Number.isFinite(numero)) {
    return '—';
  }
  return `${NUMERO.format(numero)} kg`;
}

export function formatCurrency(valor: number | string | null | undefined): string {
  const numero = Number(valor ?? 0);
  if (!Number.isFinite(numero)) {
    return '—';
  }
  return MOEDA.format(numero);
}

/** Preco por kg: o contrato usa 4 casas decimais (USD/kg). */
export function formatUnitPrice(valor: number | string | null | undefined): string {
  const numero = Number(valor ?? 0);
  if (!Number.isFinite(numero)) {
    return '—';
  }
  return MOEDA_PRECISA.format(numero);
}

export function formatNumber(valor: number | string | null | undefined): string {
  const numero = Number(valor ?? 0);
  if (!Number.isFinite(numero)) {
    return '—';
  }
  return NUMERO.format(numero);
}

export function formatInteger(valor: number | string | null | undefined): string {
  const numero = Number(valor ?? 0);
  if (!Number.isFinite(numero)) {
    return '—';
  }
  return NUMERO_INTEIRO.format(numero);
}

export function formatPercent(valor: number | string | null | undefined): string {
  const numero = Number(valor ?? 0);
  if (!Number.isFinite(numero)) {
    return '—';
  }
  return PERCENTUAL.format(numero / 100);
}

function paraData(valor: string | Date | null | undefined): Date | null {
  if (!valor) {
    return null;
  }
  const data = valor instanceof Date ? valor : new Date(valor);
  return Number.isNaN(data.getTime()) ? null : data;
}

export function formatDate(valor: string | Date | null | undefined): string {
  const data = paraData(valor);
  if (!data) {
    return '—';
  }
  return new Intl.DateTimeFormat('pt-BR', { timeZone: 'UTC' }).format(data);
}

export function formatDateTime(valor: string | Date | null | undefined): string {
  const data = paraData(valor);
  if (!data) {
    return '—';
  }
  return new Intl.DateTimeFormat('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'short',
    timeZone: 'UTC',
  }).format(data);
}

const ROTULOS: Record<string, string> = {
  APROVADO: 'Aprovado',
  REPROVADO: 'Reprovado',
  NAO_INSPECIONADO: 'Não inspecionado',
  PREPARACAO: 'Em preparação',
  EM_TRANSITO: 'Em trânsito',
  ENTREGUE: 'Entregue',
  CANCELADO: 'Cancelado',
  PENDENTE: 'Pendente',
  PAGO: 'Pago',
  ATRASADO: 'Atrasado',
  INSPECTOR: 'Inspetor',
  RESPONSAVEL_EMBARQUE: 'Responsável por embarque',
  OUTRO: 'Outro',
  CAIXA: 'Caixa',
  PALETE: 'Palete',
  CERTIFICADO_FITOSSANITARIO: 'Certificado fitossanitário',
  INVOICE: 'Invoice',
  NOTA_FISCAL: 'Nota fiscal',
};

export function formatEnumLabel(valor: string | null | undefined): string {
  if (!valor) {
    return '—';
  }
  return ROTULOS[valor] ?? valor;
}

/**
 * Devolve a URL apenas quando ela usa um esquema seguro (`http`/`https`).
 * Qualquer outro esquema (ex.: `javascript:`) e descartado: o link nao e
 * renderizado. O backend tambem valida o esquema na entrada.
 */
export function safeUrl(valor: string | null | undefined): string | null {
  if (!valor) {
    return null;
  }
  const texto = valor.trim();
  if (!/^https?:\/\//i.test(texto)) {
    return null;
  }
  return texto;
}
