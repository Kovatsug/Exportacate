'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useId, useState, type ReactNode } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { podeAcessar } from '@/lib/permissions';

interface NavItem {
  href: string;
  label: string;
  icon: ReactNode;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const ICON = 'h-5 w-5 shrink-0';

function icone(caminho: string): ReactNode {
  const comum = { className: ICON, fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, viewBox: '0 0 24 24' } as const;
  switch (caminho) {
    case 'dashboard':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z" />
        </svg>
      );
    case 'fazendas':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6" />
        </svg>
      );
    case 'pomares':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 21V9m0 0c0-3 2-5 5-5 0 3-2 5-5 5zm0 0c0-3-2-5-5-5 0 3 2 5 5 5z" />
        </svg>
      );
    case 'lotes':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M4 7l8-4 8 4-8 4-8-4zm0 0v10l8 4 8-4V7M12 11v10" />
        </svg>
      );
    case 'inspecoes':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m5 2a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      );
    case 'atribuicoes':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5h6m-5 4h4m-6 4h8M5 3h14v18H5z" />
        </svg>
      );
    case 'embalagens':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 8l9-5 9 5-9 5-9-5zm0 0v8l9 5 9-5V8M12 13v8" />
        </svg>
      );
    case 'embarques':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 17l2-5h14l2 5M5 12V7h8l4 3h2M3 17h18M7 20a1.5 1.5 0 100-3 1.5 1.5 0 000 3zm10 0a1.5 1.5 0 100-3 1.5 1.5 0 000 3z" />
        </svg>
      );
    case 'documentos':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M14 3v5h5M7 3h7l5 5v13H7V3zm0 9h7m-7 4h7" />
        </svg>
      );
    case 'clientes':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2m14-9a4 4 0 10-8 0 4 4 0 008 0zM18 8a4 4 0 011 7.75" />
        </svg>
      );
    case 'pedidos':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5h6m-5 4h4m-6 4h8M5 3h14v18H5z" />
        </svg>
      );
    case 'pagamentos':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 6h18v12H3zM3 10h18M7 15h3" />
        </svg>
      );
    case 'funcionarios':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 12a4 4 0 100-8 4 4 0 000 8zm-8 9a8 8 0 1116 0" />
        </svg>
      );
    case 'usuarios':
      return (
        <svg {...comum} aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M17 20h5v-1a4 4 0 00-3-3.87M9 20H4v-1a5 5 0 019.33-2.59M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 12a2 2 0 11-4 0 2 2 0 014 0z" />
        </svg>
      );
    default:
      return null;
  }
}

const GRUPOS: NavGroup[] = [
  {
    title: 'Visão geral',
    items: [{ href: '/dashboard', label: 'Dashboard', icon: icone('dashboard') }],
  },
  {
    title: 'Produção',
    items: [
      { href: '/fazendas', label: 'Fazendas', icon: icone('fazendas') },
      { href: '/pomares', label: 'Pomares', icon: icone('pomares') },
      { href: '/lotes', label: 'Lotes de colheita', icon: icone('lotes') },
      { href: '/inspecoes', label: 'Inspeções', icon: icone('inspecoes') },
      { href: '/atribuicoes', label: 'Atribuições', icon: icone('atribuicoes') },
    ],
  },
  {
    title: 'Logística',
    items: [
      { href: '/embalagens', label: 'Embalagens', icon: icone('embalagens') },
      { href: '/embarques', label: 'Embarques', icon: icone('embarques') },
      { href: '/documentos', label: 'Documentos', icon: icone('documentos') },
    ],
  },
  {
    title: 'Comercial',
    items: [
      { href: '/clientes', label: 'Clientes', icon: icone('clientes') },
      { href: '/pedidos', label: 'Pedidos', icon: icone('pedidos') },
      { href: '/pagamentos', label: 'Pagamentos', icon: icone('pagamentos') },
    ],
  },
  {
    title: 'Operação',
    items: [{ href: '/funcionarios', label: 'Funcionários', icon: icone('funcionarios') }],
  },
  {
    title: 'Administração',
    items: [{ href: '/admin/usuarios', label: 'Usuários', icon: icone('usuarios') }],
  },
];

function iniciais(nome: string | null | undefined): string {
  if (!nome) {
    return '—';
  }
  const partes = nome.trim().split(/\s+/).filter(Boolean);
  if (partes.length === 0) {
    return '—';
  }
  if (partes.length === 1) {
    return partes[0].slice(0, 2).toUpperCase();
  }
  return `${partes[0][0]}${partes[partes.length - 1][0]}`.toUpperCase();
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [menuAberto, setMenuAberto] = useState(false);
  const idOrganizacao = useId();

  const {
    usuario,
    organizacoes,
    organizacaoAtiva,
    permissoes,
    ehAdminPlataforma,
    trocarOrganizacao,
    sair,
  } = useAuth();

  useEffect(() => {
    setMenuAberto(false);
  }, [pathname]);

  /** Itens visiveis para o usuario (filtro por permissao). */
  const grupos = GRUPOS.map((grupo) => ({
    ...grupo,
    items: grupo.items.filter((item) => podeAcessar(permissoes, item.href)),
  })).filter((grupo) => grupo.items.length > 0);

  const conteudo = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 border-b border-gray-800/60 px-5 py-4">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary-600 text-lg font-bold text-white">
          E
        </span>
        <div>
          <p className="text-sm font-semibold leading-tight text-white">Exportacate</p>
          <p className="text-[11px] leading-tight text-gray-400">Gestão de exportação</p>
        </div>
        <button
          type="button"
          className="ml-auto rounded-md p-1 text-gray-400 hover:bg-gray-800 hover:text-white lg:hidden"
          onClick={() => setMenuAberto(false)}
          aria-label="Fechar menu"
        >
          <svg className="h-5 w-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
            <path d="M6.28 5.22a.75.75 0 00-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 101.06 1.06L10 11.06l3.72 3.72a.75.75 0 101.06-1.06L11.06 10l3.72-3.72a.75.75 0 10-1.06-1.06L10 8.94 6.28 5.22z" />
          </svg>
        </button>
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4" aria-label="Navegação principal">
        {grupos.map((grupo) => (
          <div key={grupo.title}>
            <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-gray-500">
              {grupo.title}
            </p>
            <ul className="space-y-0.5">
              {grupo.items.map((item) => {
                const ativo = pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      aria-current={ativo ? 'page' : undefined}
                      className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors ${
                        ativo
                          ? 'bg-primary-600/20 font-medium text-primary-300 ring-1 ring-inset ring-primary-500/40'
                          : 'text-gray-300 hover:bg-gray-800/70 hover:text-white'
                      }`}
                    >
                      {item.icon}
                      <span className="truncate">{item.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-gray-800/60 px-4 py-3">
        {/* O seletor aparece para quem pode trocar de tenant: o administrador
            da plataforma (mesmo com uma unica organizacao) e quem tem mais
            de um vinculo. */}
        {ehAdminPlataforma || organizacoes.length > 1 ? (
          <div className="mb-3">
            <label
              htmlFor={idOrganizacao}
              className="block text-[11px] font-semibold uppercase tracking-wider text-gray-500"
            >
              Organização
            </label>
            <select
              id={idOrganizacao}
              value={organizacaoAtiva?.id ?? organizacoes[0]?.id ?? ''}
              onChange={(evento) => void trocarOrganizacao(evento.target.value)}
              className="mt-1 w-full rounded-md border border-gray-700 bg-gray-800 px-2 py-1.5 text-xs text-gray-100 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            >
              {organizacoes.map((organizacao) => (
                <option key={organizacao.id} value={organizacao.id}>
                  {organizacao.nome}
                </option>
              ))}
            </select>
          </div>
        ) : null}

        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary-100 text-xs font-semibold text-primary-700">
            {iniciais(usuario?.nome)}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium leading-tight text-white">
              {usuario?.nome ?? 'Usuário'}
            </p>
            <p className="truncate text-[11px] leading-tight text-gray-400">{usuario?.email ?? ''}</p>
          </div>
          <button
            type="button"
            onClick={() => void sair()}
            className="shrink-0 rounded-md border border-gray-700 px-2 py-1 text-[11px] font-medium text-gray-300 transition-colors hover:bg-gray-800 hover:text-white"
          >
            Sair
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-gray-50">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 bg-gray-900 lg:block">{conteudo}</aside>

      {menuAberto ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="absolute inset-0 bg-gray-900/60"
            onClick={() => setMenuAberto(false)}
            aria-hidden="true"
          />
          <aside className="relative h-full w-72 max-w-[85vw] bg-gray-900 shadow-xl">{conteudo}</aside>
        </div>
      ) : null}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-gray-200 bg-white/95 px-4 backdrop-blur sm:px-6">
          <button
            type="button"
            onClick={() => setMenuAberto(true)}
            className="rounded-md p-1.5 text-gray-600 hover:bg-gray-100 hover:text-gray-900 lg:hidden"
            aria-label="Abrir menu"
          >
            <svg className="h-5 w-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
              <path d="M3 5.5A.5.5 0 013.5 5h13a.5.5 0 010 1h-13a.5.5 0 01-.5-.5zM3 10a.5.5 0 01.5-.5h13a.5.5 0 01.5.5 0 01-.5.5h-13A.5.5 0 013 10zm0 4.5a.5.5 0 01.5-.5h13a.5.5 0 01.5.5 0 01-.5.5h-13a.5.5 0 01-.5-.5z" />
            </svg>
          </button>
          <div className="lg:hidden">
            <span className="text-sm font-semibold text-gray-900">Exportacate</span>
          </div>
          <div className="ml-auto flex items-center gap-3">
            {organizacaoAtiva ? (
              <span className="hidden rounded-full bg-primary-50 px-2.5 py-1 text-xs font-medium text-primary-700 ring-1 ring-inset ring-primary-200 sm:inline">
                {organizacaoAtiva.nome}
              </span>
            ) : null}
            <span className="hidden text-xs text-gray-500 md:inline">
              Ciclo de exportação: colheita → inspeção → embalagem → embarque → pagamento
            </span>
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-primary-100 text-xs font-semibold text-primary-700">
              {iniciais(usuario?.nome)}
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:py-8">{children}</main>
      </div>
    </div>
  );
}
