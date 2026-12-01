import type { ReactNode } from 'react';
import { AppShell } from '@/components/layout/AppShell';
import { PermissionGuard } from '@/components/auth/PermissionGuard';
import { AuthProvider } from '@/contexts/AuthContext';

/** A pagina protegida depende da sessao: nunca e gerada estaticamente. */
export const dynamic = 'force-dynamic';

/**
 * Layout das paginas protegidas.
 *
 * A validacao de sessao e feita **no cliente** pelo AuthContext, que envia
 * o cabeçalho `X-Contexto-Aba` (do sessionStorage desta aba) ao BFF. Assim
 * cada aba tem o seu proprio contexto de autenticacao: o cookie HttpOnly e
 * compartilhado entre abas nao pode sobrescrever a identidade de outra aba.
 *
 * Nao ha verificacao de sessao no servidor (SSR) porque o servidor nao tem
 * acesso ao `sessionStorage` da aba: nao saberia qual contexto de aba está
 * ativo. A verificacao do cookie no middleware e apenas um heuristico; a
 * decisao definitiva e sempre do BFF + AuthContext da aba corrente.
 */
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <AuthProvider>
      <AppShell>
        <PermissionGuard>{children}</PermissionGuard>
      </AppShell>
    </AuthProvider>
  );
}
