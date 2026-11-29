import type { ReactNode } from 'react';

export interface Column<T> {
  key: string;
  header: string;
  render?: (row: T) => ReactNode;
  className?: string;
  align?: 'left' | 'center' | 'right';
  sortable?: boolean;
}

export interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  loading?: boolean;
  emptyState?: ReactNode;
  caption?: string;
  sortKey?: string;
  sortOrder?: 'asc' | 'desc';
  onSort?: (key: string) => void;
}

function alignClass(align: Column<unknown>['align']): string {
  if (align === 'right') return 'text-right';
  if (align === 'center') return 'text-center';
  return 'text-left';
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  emptyState,
  caption,
  sortKey,
  sortOrder = 'asc',
  onSort,
}: DataTableProps<T>) {
  if (!loading && rows.length === 0) {
    return <>{emptyState ?? null}</>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-gray-200 text-sm">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead className="bg-gray-50">
          <tr>
            {columns.map((coluna) => {
              const sortable = Boolean(coluna.sortable && onSort);
              const ativa = sortKey === coluna.key;
              return (
                <th
                  key={coluna.key}
                  scope="col"
                  className={`px-4 py-3 text-xs font-semibold uppercase tracking-wide text-gray-600 ${alignClass(coluna.align)}`}
                >
                  {sortable ? (
                    <button
                      type="button"
                      onClick={() => onSort?.(coluna.key)}
                      className="inline-flex items-center gap-1 hover:text-gray-900"
                    >
                      {coluna.header}
                      <span aria-hidden="true" className="text-[10px]">
                        {ativa ? (sortOrder === 'asc' ? '▲' : '▼') : '↕'}
                      </span>
                    </button>
                  ) : (
                    coluna.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100 bg-white">
          {loading
            ? Array.from({ length: 5 }).map((_, indice) => (
                <tr key={`skeleton-${indice}`}>
                  {columns.map((coluna) => (
                    <td key={coluna.key} className="px-4 py-3">
                      <span className="block h-3 w-full animate-pulse rounded bg-gray-200" />
                    </td>
                  ))}
                </tr>
              ))
            : rows.map((linha) => (
                <tr key={rowKey(linha)} className="transition-colors hover:bg-gray-50/80">
                  {columns.map((coluna) => (
                    <td
                      key={coluna.key}
                      className={`px-4 py-3 text-gray-700 ${alignClass(coluna.align)} ${coluna.className ?? ''}`}
                    >
                      {coluna.render ? coluna.render(linha) : String(linha[coluna.key as keyof T] ?? '—')}
                    </td>
                  ))}
                </tr>
              ))}
        </tbody>
      </table>
    </div>
  );
}
