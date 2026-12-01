'use client';

/**
 * Primeiro acesso / troca de senha.
 *
 * Exige sessao valida (o middleware protege a rota) e usa
 * `POST /api/auth/senha`. Depois da troca o usuario entra novamente.
 */

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ApiError, apiPost, mensagemDeErro } from '@/lib/api';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { FormField, Input } from '@/components/ui/Form';

const TAMANHO_MINIMO = 8;

export default function PrimeiroAcessoPage() {
  const router = useRouter();

  const [senhaAtual, setSenhaAtual] = useState('');
  const [novaSenha, setNovaSenha] = useState('');
  const [confirmacao, setConfirmacao] = useState('');
  const [erro, setErro] = useState<string | null>(null);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [enviando, setEnviando] = useState(false);
  const [concluido, setConcluido] = useState<string | null>(null);

  const enviar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setErro(null);
    setErros({});

    const campos: Record<string, string> = {};
    if (!senhaAtual) {
      campos.senha_atual = 'Informe a senha atual.';
    }
    if (!novaSenha) {
      campos.nova_senha = 'Informe a nova senha.';
    } else if (novaSenha.length < TAMANHO_MINIMO) {
      campos.nova_senha = `A nova senha deve ter ao menos ${TAMANHO_MINIMO} caracteres.`;
    }
    if (novaSenha && novaSenha !== confirmacao) {
      campos.confirmacao = 'As senhas não conferem.';
    }
    if (Object.keys(campos).length > 0) {
      setErros(campos);
      return;
    }

    setEnviando(true);
    try {
      const resposta = await apiPost<{ mensagem: string }>('/auth/senha', {
        senha_atual: senhaAtual,
        nova_senha: novaSenha,
      });
      setConcluido(resposta.data?.mensagem ?? 'Senha alterada com sucesso.');
      // A sessao atual e revogada pelo backend: volta para o login.
      try {
        await apiPost('/auth/logout');
      } catch {
        // O cookie e removido pelo BFF mesmo se o backend falhar.
      }
      setTimeout(() => {
        router.replace('/login');
        router.refresh();
      }, 1500);
    } catch (capturado) {
      if (capturado instanceof ApiError && capturado.details) {
        setErros(capturado.details);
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
          <span className="mx-auto mb-4 flex h-12 w-9 items-center justify-center rounded-xl bg-primary-600 text-xl font-bold text-white">
            E
          </span>
          <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
            Definir nova senha
          </h1>
          <p className="mt-1 text-sm text-gray-600">
            Por segurança, defina uma senha própria antes de usar o sistema.
          </p>
        </div>

        <Card className="p-6">
          {concluido ? (
            <div
              role="status"
              className="rounded-lg border border-primary-200 bg-primary-50 px-4 py-3 text-sm text-primary-800"
            >
              {concluido} Redirecionando para o login…
            </div>
          ) : (
            <>
              {erro ? (
                <div
                  role="alert"
                  className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
                >
                  {erro}
                </div>
              ) : null}

              <form onSubmit={enviar} className="space-y-4" noValidate>
                <FormField
                  label="Senha atual"
                  htmlFor="senha_atual"
                  required
                  error={erros.senha_atual}
                >
                  <Input
                    id="senha_atual"
                    name="senha_atual"
                    type="password"
                    autoComplete="current-password"
                    value={senhaAtual}
                    onChange={(evento) => setSenhaAtual(evento.target.value)}
                    invalid={Boolean(erros.senha_atual)}
                    required
                  />
                </FormField>

                <FormField
                  label="Nova senha"
                  htmlFor="nova_senha"
                  required
                  error={erros.nova_senha}
                  hint={`Use ao menos ${TAMANHO_MINIMO} caracteres.`}
                >
                  <Input
                    id="nova_senha"
                    name="nova_senha"
                    type="password"
                    autoComplete="new-password"
                    value={novaSenha}
                    onChange={(evento) => setNovaSenha(evento.target.value)}
                    invalid={Boolean(erros.nova_senha)}
                    required
                  />
                </FormField>

                <FormField
                  label="Confirmar nova senha"
                  htmlFor="confirmacao"
                  required
                  error={erros.confirmacao}
                >
                  <Input
                    id="confirmacao"
                    name="confirmacao"
                    type="password"
                    autoComplete="new-password"
                    value={confirmacao}
                    onChange={(evento) => setConfirmacao(evento.target.value)}
                    invalid={Boolean(erros.confirmacao)}
                    required
                  />
                </FormField>

                <Button type="submit" fullWidth loading={enviando}>
                  Salvar nova senha
                </Button>
              </form>
            </>
          )}

          <div className="mt-4 border-t border-gray-100 pt-4 text-center">
            <Link href="/login" className="text-sm font-medium text-primary-700 hover:underline">
              Voltar para o login
            </Link>
          </div>
        </Card>
      </div>
    </div>
  );
}
