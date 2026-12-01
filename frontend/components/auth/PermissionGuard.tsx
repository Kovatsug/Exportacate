'use client';

/**
 * Guarda de permissao por rota.
 *
 * Usa o mapa `lib/permissions.ts` para decidir se a pagina atual pode ser
 * exibida. A autorizacao definitiva continua no backend: aqui evitamos
 * apenas mostrar telas que o usuario nao pode acessar.
 */

import { usePathname } from 'next/navigation';
import type { ReactNode } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { podeAcessar, permissaoDaRota } from '@/lib/permissions';
import { Card } from '@/components/ui/Card';
import { ErrorState, Loading } from '@/components/ui/States';

export function PermissionGuard({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { permissoes, carregando, autenticado } = useAuth();

  if (carregando || !autenticado) {
    return <Loading label="Carregando permissões…" />;
  }

  const permissao = permissaoDaRota(pathname);
  if (permissao && !podeAcessar(permissoes, pathname)) {
    return (
      <Card>
        <ErrorState
          title="Acesso negado"
          message="Você não tem permissão para acessar esta página. Fale com o administrador da organização."
        />
      </Card>
    );
  }

  return <>{children}</>;
}
