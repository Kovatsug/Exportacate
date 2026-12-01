'use client';

/**
 * Recuperacao de senha.
 *
 * A resposta de `POST /api/auth/recuperar-senha` e sempre neutra (nao revela
 * se o e-mail existe). Em desenvolvimento o backend pode devolver o token
 * de recuperacao; nesse caso a tela oferece o passo de redefinicao.
 */

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { ApiError, apiPost, mensagemDeErro } from '@/lib/api';
import type { RecuperarSenhaResultado, RedefinirSenhaResultado } from '@/lib/types';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { FormField, Input } from '@/components/ui/Form';

const TAMANHO_MINIMO = 8;

export default function RecuperarSenhaPage() {
  const [email, setEmail] = useState('');
  const [mensagem, setMensagem] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [enviando, setEnviando] = useState(false);

  const [novaSenha, setNovaSenha] = useState('');
  const [confirmacao, setConfirmacao] = useState('');
  const [redefinido, setRedefinido] = useState<string | null>(null);
  const [enviandoRedefinicao, setEnviandoRedefinicao] = useState(false);

  const solicitar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setErro(null);
    setErros({});

    if (!email.trim()) {
      setErros({ email: 'Informe o e-mail.' });
      return;
    }

    setEnviando(true);
    try {
      const resposta = await apiPost<RecuperarSenhaResultado>('/auth/recuperar-senha', {
        email: email.trim(),
      });
      setMensagem(
        resposta.data?.mensagem ??
          'Se o e-mail estiver cadastrado, enviaremos as instruções de recuperação.',
      );
      // Somente em desenvolvimento o backend expoe o token.
      setToken(resposta.data?.token ?? null);
    } catch (capturado) {
      if (capturado instanceof ApiError && capturado.details) {
        setErros(capturado.details);
      }
      setErro(mensagemDeErro(capturado));
    } finally {
      setEnviando(false);
    }
  };

  const redefinir = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setErro(null);
    setErros({});

    const campos: Record<string, string> = {};
    if (!token) {
      campos.token = 'Token de recuperação não disponível.';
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

    setEnviandoRedefinicao(true);
    try {
      const resposta = await apiPost<RedefinirSenhaResultado>('/auth/redefinir-senha', {
        token,
        nova_senha: novaSenha,
      });
      setRedefinido(resposta.data?.mensagem ?? 'Senha redefinida com sucesso.');
    } catch (capturado) {
      if (capturado instanceof ApiError && capturado.details) {
        setErros(capturado.details);
      }
      setErro(mensagemDeErro(capturado));
    } finally {
      setEnviandoRedefinicao(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gray-50 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <span className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-primary-600 text-xl font-bold text-white">
            E
          </span>
          <h1 className="text-2xl font-semibold tracking-tight text-gray-900">
            Recuperar senha
          </h1>
          <p className="mt-1 text-sm text-gray-600">
            Informe o e-mail cadastrado para solicitar as instruções de recuperação.
          </p>
        </div>

        <Card className="p-6">
          {erro ? (
            <div
              role="alert"
              className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
            >
              {erro}
            </div>
          ) : null}

          {redefinido ? (
            <div
              role="status"
              className="rounded-lg border border-primary-200 bg-primary-50 px-4 py-3 text-sm text-primary-800"
            >
              {redefinido}{' '}
              <Link href="/login" className="font-semibold underline">
                Entrar
              </Link>
            </div>
          ) : (
            <>
              {mensagem ? (
                <div
                  role="status"
                  className="mb-4 rounded-lg border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-800"
                >
                  {mensagem}
                </div>
              ) : null}

              <form onSubmit={solicitar} className="space-y-4" noValidate>
                <FormField label="E-mail" htmlFor="email" required error={erros.email}>
                  <Input
                    id="email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(evento) => setEmail(evento.target.value)}
                    invalid={Boolean(erros.email)}
                    placeholder="seu.email@empresa.com"
                    required
                  />
                </FormField>

                <Button type="submit" fullWidth loading={enviando}>
                  Enviar instruções
                </Button>
              </form>

              {token ? (
                <form
                  onSubmit={redefinir}
                  className="mt-6 space-y-4 border-t border-gray-100 pt-6"
                  noValidate
                >
                  <div>
                    <h2 className="text-sm font-semibold text-gray-900">Definir nova senha</h2>
                    <p className="mt-0.5 text-xs text-gray-500">
                      Token de recuperação disponível apenas em ambiente de desenvolvimento.
                    </p>
                  </div>

                  <FormField label="Token de recuperação" htmlFor="token" required error={erros.token}>
                    <Input
                      id="token"
                      name="token"
                      value={token}
                      onChange={(evento) => setToken(evento.target.value)}
                      invalid={Boolean(erros.token)}
                      className="font-mono text-xs"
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

                  <Button type="submit" fullWidth loading={enviandoRedefinicao}>
                    Redefinir senha
                  </Button>
                </form>
              ) : null}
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
