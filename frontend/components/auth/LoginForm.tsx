'use client';

/**
 * Formulario de login.
 *
 * O `POST /api/auth/login` e feito pelo BFF: o token volta em cookie
 * `HttpOnly` e nunca e exposto ao JavaScript.
 */

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ApiError, mensagemDeErro } from '@/lib/api';
import { useAuth } from '@/hooks/useAuth';
import { Button } from '@/components/ui/Button';
import { FormField, Input } from '@/components/ui/Form';

export function LoginForm({ destino = '/dashboard' }: { destino?: string }) {
  const router = useRouter();
  const { entrar } = useAuth();

  const [email, setEmail] = useState('');
  const [senha, setSenha] = useState('');
  const [erro, setErro] = useState<string | null>(null);
  const [erroCampo, setErroCampo] = useState<Record<string, string>>({});
  const [enviando, setEnviando] = useState(false);

  const enviar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setErro(null);
    setErroCampo({});

    const campos: Record<string, string> = {};
    if (!email.trim()) {
      campos.email = 'Informe o e-mail.';
    }
    if (!senha) {
      campos.senha = 'Informe a senha.';
    }
    if (Object.keys(campos).length > 0) {
      setErroCampo(campos);
      return;
    }

    setEnviando(true);
    try {
      const contexto = await entrar(email, senha);
      if (contexto?.usuario.deve_trocar_senha) {
        router.replace('/primeiro-acesso');
        router.refresh();
        return;
      }
      router.replace(destino);
      router.refresh();
    } catch (capturado) {
      if (capturado instanceof ApiError && capturado.details) {
        setErroCampo(capturado.details);
      }
      setErro(mensagemDeErro(capturado));
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gray-50 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <span className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-primary-600 text-xl font-bold text-white">
            E
          </span>
          <h1 className="text-2xl font-semibold tracking-tight text-gray-900">Exportacate</h1>
          <p className="mt-1 text-sm text-gray-600">
            Gestão de exportação de abacates: do pomar ao pagamento.
          </p>
        </div>

        <div className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-gray-900">Entrar</h2>
          <p className="mt-0.5 text-sm text-gray-500">
            Use as credenciais fornecidas pelo administrador da organização.
          </p>

          {erro ? (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
            >
              {erro}
            </div>
          ) : null}

          <form onSubmit={enviar} className="mt-5 space-y-4" noValidate>
            <FormField label="E-mail" htmlFor="email" required error={erroCampo.email}>
              <Input
                id="email"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(evento) => setEmail(evento.target.value)}
                invalid={Boolean(erroCampo.email)}
                placeholder="seu.email@empresa.com"
                required
              />
            </FormField>

            <FormField label="Senha" htmlFor="senha" required error={erroCampo.senha}>
              <Input
                id="senha"
                name="senha"
                type="password"
                autoComplete="current-password"
                value={senha}
                onChange={(evento) => setSenha(evento.target.value)}
                invalid={Boolean(erroCampo.senha)}
                required
              />
            </FormField>

            <Button type="submit" fullWidth loading={enviando}>
              Entrar
            </Button>
          </form>

          <div className="mt-4 border-t border-gray-100 pt-4 text-center">
            <Link
              href="/recuperar-senha"
              className="text-sm font-medium text-primary-700 hover:underline"
            >
              Esqueci minha senha
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
