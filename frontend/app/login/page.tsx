import type { Metadata } from 'next';
import { LoginForm } from '@/components/auth/LoginForm';
import { AuthProvider } from '@/contexts/AuthContext';

export const metadata: Metadata = {
  title: 'Entrar',
};

/** Destino valido (interno) para redirecionar apos o login. */
function destinoSeguro(valor: string | string[] | undefined): string {
  if (typeof valor !== 'string') {
    return '/dashboard';
  }
  if (!valor.startsWith('/') || valor.startsWith('//')) {
    return '/dashboard';
  }
  return valor;
}

export default function LoginPage({
  searchParams,
}: {
  searchParams: { next?: string | string[] };
}) {
  return (
    <AuthProvider>
      <LoginForm destino={destinoSeguro(searchParams?.next)} />
    </AuthProvider>
  );
}
