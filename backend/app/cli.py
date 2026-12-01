"""CLI de administracao do Exportacate.

Ferramenta de linha de comando para criar os **primeiros** acessos do sistema
(administradores de plataforma e de organizacao) e para inspecionar as
organizacoes cadastradas.

Executar a partir da pasta ``backend/``::

    poetry run python -m app.cli --help
    poetry run python -m app.cli admin-plataforma --email admin@exemplo.com --nome "Admin"
    poetry run python -m app.cli admin-organizacao --email dono@exemplo.com --nome "Dono" \
        --organizacao exportacate-demo
    poetry run python -m app.cli organizacoes

Politica de senha (obrigatoria):

- **nao existe senha padrao**: sem ``--senha`` ou ``--interativo``, a CLI
  **gera** uma senha aleatoria e a exibe **uma unica vez**;
- ``--senha`` aceita uma senha explicita (util para automacao) — attention:
  o valor fica no historico do shell, prefira ``--interativo``;
- ``--interativo`` pede a senha com confirmacao, sem eco no terminal;
- todos os usuarios criados nascem com **troca de senha obrigatoria**
  (``--sem-troca-obrigatoria`` desliga esse comportamento).

Esta CLI e a **unica** forma de criar o vinculo de administrador da
plataforma: nenhum endpoint HTTP permite autoelevacao de privilegio.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import Any

from app.exceptions import ExportacateError
from app.services.bootstrap_service import (
    ResultadoBootstrap,
    criar_admin_organizacao,
    criar_admin_plataforma,
    criar_organizacao,
    criar_usuario_organizacao,
    gerar_senha_aleatoria,
    listar_organizacoes,
)


def _construir_parser() -> argparse.ArgumentParser:
    """Monta o parser de argumentos da CLI."""
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Administracao do Exportacate (bootstrap de administradores).",
    )
    subcomandos = parser.add_subparsers(dest="comando", required=True)

    def _comum(destino: argparse.ArgumentParser) -> None:
        destino.add_argument("--email", required=True, help="E-mail de login do usuario.")
        destino.add_argument("--nome", required=True, help="Nome do usuario.")
        grupo = destino.add_mutually_exclusive_group()
        grupo.add_argument(
            "--senha",
            help="Senha explicita (fica no historico do shell; prefira --interativo).",
        )
        grupo.add_argument(
            "--interativo",
            action="store_true",
            help="Solicita a senha no terminal, com confirmacao.",
        )
        destino.add_argument(
            "--sem-troca-obrigatoria",
            action="store_true",
            help="Nao exige troca de senha no primeiro acesso.",
        )

    plataforma = subcomandos.add_parser(
        "admin-plataforma",
        help="Cria o administrador global da plataforma (ADMIN_PLATAFORMA).",
    )
    _comum(plataforma)

    admin_org = subcomandos.add_parser(
        "admin-organizacao",
        help="Cria o administrador de uma organizacao existente (ADMIN_ORGANIZACAO).",
    )
    _comum(admin_org)
    admin_org.add_argument(
        "--organizacao",
        required=True,
        help="Slug ou id da organizacao.",
    )
    admin_org.add_argument(
        "--criar-organizacao",
        metavar="NOME",
        help="Cria a organizacao com este nome (e usa o slug derivado).",
    )
    admin_org.add_argument(
        "--slug",
        help="Slug da organizacao criada por --criar-organizacao.",
    )
    admin_org.add_argument(
        "--documento",
        help="CNPJ/CPF da organizacao criada por --criar-organizacao.",
    )

    usuario = subcomandos.add_parser(
        "usuario-organizacao",
        help="Cria um usuario com papel de organizacao (ADMIN_ORGANIZACAO, GERENTE, FUNCIONARIO).",
    )
    _comum(usuario)
    usuario.add_argument("--organizacao", required=True, help="Slug ou id da organizacao.")
    usuario.add_argument(
        "--papel",
        default="FUNCIONARIO",
        help="Papel de organizacao (padrao: FUNCIONARIO).",
    )

    organizacao = subcomandos.add_parser(
        "organizacao",
        help="Cria uma organizacao (tenant) sem criar usuario.",
    )
    organizacao.add_argument("--nome", required=True, help="Nome da organizacao.")
    organizacao.add_argument("--slug", help="Slug (padrao: derivado do nome).")
    organizacao.add_argument("--documento", help="CNPJ/CPF da organizacao.")

    subcomandos.add_parser("organizacoes", help="Lista as organizacoes cadastradas.")

    return parser


def _obter_senha(args: argparse.Namespace) -> tuple[str, bool]:
    """Resolve a senha a usar.

    Devolve `(senha, gerada)`, onde `gerada` indica que a senha foi criada
    aleatoriamente (e portanto precisa ser exibida ao operador).
    """
    senha = getattr(args, "senha", None)
    if senha:
        return senha, False
    if getattr(args, "interativo", False):
        primeira = getpass.getpass("Senha: ")
        confirmacao = getpass.getpass("Confirmar senha: ")
        if primeira != confirmacao:
            raise SystemExit("As senhas informadas nao conferem.")
        if not primeira:
            raise SystemExit("A senha nao pode ser vazia.")
        return primeira, False
    return gerar_senha_aleatoria(), True


def _exibir_resultado(resultado: ResultadoBootstrap, senha: str | None) -> None:
    """Mostra o resumo da operacao (e a senha, quando gerada)."""
    acao = "criado" if resultado.criado else "reaproveitado"
    print("")  # noqa: T201
    print(f" Usuario {acao}: {resultado.usuario.nome} <{resultado.usuario.email}>")  # noqa: T201
    print(f" Papel: {resultado.papel}")  # noqa: T201
    if resultado.organizacao is not None:
        print(  # noqa: T201
            f" Organizacao: {resultado.organizacao.nome} ({resultado.organizacao.slug})"
        )
    if senha:
        print("")  # noqa: T201
        print(" Senha gerada (exibida apenas nesta execucao):")  # noqa: T201
        print(f"   {senha}")  # noqa: T201
    print("")  # noqa: T201
    print(" Altere a senha no primeiro acesso e guarde-a em local seguro.")  # noqa: T201
    print("")  # noqa: T201


def _executar(args: argparse.Namespace) -> int:
    """Executa o subcomando escolhido."""
    from app import create_app

    app = create_app(os.environ.get("FLASK_ENV", "default"))

    with app.app_context():
        if args.comando == "admin-plataforma":
            senha, gerada = _obter_senha(args)
            resultado = criar_admin_plataforma(
                args.nome,
                args.email,
                senha,
                deve_trocar_senha=not args.sem_troca_obrigatoria,
            )
            _exibir_resultado(resultado, senha if gerada else None)
            return 0

        if args.comando == "admin-organizacao":
            senha, gerada = _obter_senha(args)
            referencia = args.organizacao
            if args.criar_organizacao:
                organizacao = criar_organizacao(
                    args.criar_organizacao,
                    slug=args.slug,
                    documento=args.documento,
                )
                referencia = organizacao.slug
            resultado = criar_admin_organizacao(
                args.nome,
                args.email,
                senha,
                referencia,
                deve_trocar_senha=not args.sem_troca_obrigatoria,
            )
            _exibir_resultado(resultado, senha if gerada else None)
            return 0

        if args.comando == "usuario-organizacao":
            senha, gerada = _obter_senha(args)
            resultado = criar_usuario_organizacao(
                args.nome,
                args.email,
                senha,
                args.organizacao,
                papel=args.papel,
                deve_trocar_senha=not args.sem_troca_obrigatoria,
            )
            _exibir_resultado(resultado, senha if gerada else None)
            return 0

        if args.comando == "organizacao":
            organizacao = criar_organizacao(args.nome, slug=args.slug, documento=args.documento)
            print(  # noqa: T201
                f" Organizacao criada: {organizacao.nome} ({organizacao.slug}) [{organizacao.id}]"
            )
            return 0

        if args.comando == "organizacoes":
            organizacoes = listar_organizacoes()
            if not organizacoes:
                print(" Nenhuma organizacao cadastrada.")  # noqa: T201
                return 0
            print("")  # noqa: T201
            for item in organizacoes:
                marca = "" if item["ativo"] else " (inativa)"
                print(f"  {item['slug']:<28} {item['nome']}{marca}")  # noqa: T201
            print("")  # noqa: T201
            return 0

    raise SystemExit(f"Subcomando desconhecido: {args.comando}")


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da CLI."""
    parser = _construir_parser()
    args = parser.parse_args(argv)
    try:
        return _executar(args)
    except ExportacateError as erro:
        print(f"Erro: {erro.message}", file=sys.stderr)  # noqa: T201
        if erro.details:
            for campo, mensagem in erro.details.items():
                print(f"  - {campo}: {mensagem}", file=sys.stderr)  # noqa: T201
        return 1
    except KeyboardInterrupt:  # pragma: no cover - interacao com o usuario
        print("Operacao cancelada.", file=sys.stderr)  # noqa: T201
        return 130


def _entrypoint() -> Any:  # pragma: no cover - ponto de entrada do console
    raise SystemExit(main())


if __name__ == "__main__":
    raise SystemExit(main())
