import type { ReactNode } from 'react';

export type BadgeTone =
  | 'neutral'
  | 'success'
  | 'warning'
  | 'danger'
  | 'info'
  | 'purple';

const TONES: Record<BadgeTone, string> = {
  neutral: 'bg-gray-100 text-gray-700 ring-gray-200',
  success: 'bg-primary-50 text-primary-700 ring-primary-200',
  warning: 'bg-amber-50 text-amber-700 ring-amber-200',
  danger: 'bg-red-50 text-red-700 ring-red-200',
  info: 'bg-sky-50 text-sky-700 ring-sky-200',
  purple: 'bg-purple-50 text-purple-700 ring-purple-200',
};

/** Mapeia os enums de dominio para a cor semantica da etiqueta. */
export function toneFromStatus(valor: string | null | undefined): BadgeTone {
  switch (valor) {
    case 'APROVADO':
    case 'PAGO':
    case 'ENTREGUE':
      return 'success';
    case 'REPROVADO':
    case 'ATRASADO':
    case 'CANCELADO':
      return 'danger';
    case 'PREPARACAO':
    case 'PENDENTE':
    case 'NAO_INSPECIONADO':
      return 'warning';
    case 'EM_TRANSITO':
      return 'info';
    case 'INSPECTOR':
    case 'RESPONSAVEL_EMBARQUE':
      return 'purple';
    default:
      return 'neutral';
  }
}

export function Badge({
  children,
  tone = 'neutral',
  className = '',
}: {
  children: ReactNode;
  tone?: BadgeTone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function StatusBadge({ value, label }: { value: string | null | undefined; label: string }) {
  return <Badge tone={toneFromStatus(value)}>{label}</Badge>;
}
