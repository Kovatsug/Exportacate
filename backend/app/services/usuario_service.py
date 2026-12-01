"""Servico de gestao de usuarios, vinculos e papeis.

Este servico implementa as regras de **controle de acesso**:

- um usuario pode participar de varias organizacoes (vinculo
  `UsuarioOrganizacao`) e de varias fazendas de uma organizacao (vinculo
  `UsuarioFazenda`);
- um vinculo de nivel **fazenda** nunca concede mais privilegios do que o
  vinculo de nivel **organizacao** do mesmo usuario: quem pode apenas
  operar uma fazenda nao passa a poder gerenciar usuarios da empresa;
- um administrador de organizacao **nao** pode se elevar a administrador da
  plataforma (o vinculo de plataforma e separado e so a CLI o cria);
- um usuario nao pode remover o proprio ultimo vinculo de administracao da
  organizacao (evita deixar a organizacao sem administrador);
- a **senha e global** (tabela `usuario`): por isso somente o administrador da
  organizacao redefine a senha de terceiros, e a redefinicao e recusada
  quando o usuario participa de outra organizacao;
- a desativacao e **por organizacao**: um usuario compartilhado entre
  tenants perde o acesso apenas ao tenant em que foi desativado.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from app import db
from app.auth.permissions import (
    PAPEIS,
    PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS,
    PAPEIS_FAZENDA,
    PAPEIS_ORGANIZACAO,
    PERMISSOES_FAZENDA,
    eh_papel_de_fazenda,
    permissoes_do_papel,
)
from app.auth.senhas import gerar_hash_senha
from app.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.models import (
    Fazenda,
    Organizacao,
    Papel,
    Usuario,
    UsuarioFazenda,
    UsuarioOrganizacao,
    UsuarioPlataforma,
)


def _papel_por_codigo(codigo: str) -> Papel:
    """Papel do catalogo pelo codigo (404 quando nao existe)."""
    papel = db.session.execute(
        select(Papel).where(Papel.codigo == codigo, Papel.ativo.is_(True))
    ).scalar_one_or_none()
    if papel is None:
        raise NotFoundError(f"Papel '{codigo}' nao encontrado no catalogo.")
    return papel


def _organizacao_ativa_id() -> str:
    """Organizacao ativa do contexto de acesso."""
    from app.auth.contexto import contexto_atual, id_organizacao

    contexto = contexto_atual()
    if contexto.organizacao is None:
        raise AuthorizationError("Organizacao ativa nao informada.")
    return id_organizacao(contexto)


def _eh_admin_plataforma() -> bool:
    from app.auth.contexto import contexto_atual

    return contexto_atual().eh_admin_plataforma


def _eh_admin_da_organizacao_ativa() -> bool:
    """Indica se quem age e administrador da organizacao ativa.

    Vale tanto o administrador da organizacao (papel `ADMIN_ORGANIZACAO` no
    vinculo corrente) quanto o administrador da plataforma — que administra as
    organizacoes clientes.
    """
    from app.auth.contexto import contexto_atual

    contexto = contexto_atual()
    if contexto.eh_admin_plataforma:
        return True
    vinculo = contexto.vinculo_organizacao
    return vinculo is not None and vinculo.papel.codigo == "ADMIN_ORGANIZACAO"


class UsuarioService:
    """Regras de negocio de usuarios, vinculos e papeis."""

    # ------------------------------------------------------------------
    # Catalogo de papeis
    # ------------------------------------------------------------------
    @classmethod
    def listar_papeis(cls) -> list[dict[str, Any]]:
        """Catalogo de papeis (codigo, nivel, escopo e permissoes)."""
        return [
            {
                "codigo": definicao.codigo,
                "nome": definicao.nome,
                "nivel": definicao.nivel,
                "escopo": definicao.escopo,
                "descricao": definicao.descricao,
                "permissoes": sorted(definicao.permissoes),
            }
            for definicao in PAPEIS.values()
        ]

    @classmethod
    def sincronizar_catalogo_papeis(cls) -> int:
        """Garante que o catalogo de papeis da tabela exista e esteja ativo.

        Idempotente: roda a cada inicializacao/seed sem duplicar registros.
        """
        criados = 0
        for definicao in PAPEIS.values():
            papel = db.session.execute(
                select(Papel).where(Papel.codigo == definicao.codigo)
            ).scalar_one_or_none()
            if papel is None:
                db.session.add(
                    Papel(
                        codigo=definicao.codigo,
                        nome=definicao.nome,
                        nivel=definicao.nivel,
                        escopo=definicao.escopo,
                        descricao=definicao.descricao,
                        ativo=True,
                    )
                )
                criados += 1
            elif not papel.ativo:
                papel.ativo = True
        db.session.commit()
        return criados

    # ------------------------------------------------------------------
    # Usuarios
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        q: str | None = None,
        ativo: bool | None = None,
        organizacao_id: str | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        """Lista os usuarios com vinculo na organizacao ativa."""
        organizacao_id = organizacao_id or _organizacao_ativa_id()
        consulta = (
            select(Usuario)
            .join(
                UsuarioOrganizacao,
                UsuarioOrganizacao.usuario_id == Usuario.id,
            )
            .where(UsuarioOrganizacao.organizacao_id == organizacao_id)
            .distinct()
        )
        if q:
            termo = f"%{q.strip()}%"
            consulta = consulta.where((Usuario.nome.ilike(termo)) | (Usuario.email.ilike(termo)))
        if ativo is not None:
            consulta = consulta.where(Usuario.ativo.is_(ativo))

        total = db.session.execute(
            select(func.count()).select_from(consulta.subquery())
        ).scalar_one()
        itens = (
            db.session.execute(
                consulta.order_by(Usuario.nome).limit(per_page).offset((page - 1) * per_page)
            )
            .scalars()
            .all()
        )
        total_pages = (total + per_page - 1) // per_page if per_page else 0
        return (
            [cls._serializar(usuario, organizacao_id) for usuario in itens],
            {
                "page": page,
                "per_page": per_page,
                "total": int(total),
                "total_pages": int(total_pages),
            },
        )

    @classmethod
    def obter(cls, usuario_id: str) -> dict[str, Any]:
        """Detalhe de um usuario da organizacao ativa."""
        organizacao_id = _organizacao_ativa_id()
        vinculo = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo is None:
            raise NotFoundError("Usuario nao encontrado.")
        return cls._serializar(vinculo.usuario, organizacao_id)

    @classmethod
    def criar(
        cls,
        dados: dict[str, Any],
        *,
        senha: str | None = None,
    ) -> dict[str, Any]:
        """Cria um usuario e o vincula a organizacao ativa."""
        organizacao_id = _organizacao_ativa_id()
        nome = str(dados.get("nome") or "").strip()
        email = str(dados.get("email") or "").strip().lower()
        papel_codigo = str(dados.get("papel") or "").strip()

        if not nome:
            raise ValidationError("Campo 'nome' e obrigatorio.", details={"nome": "Obrigatorio."})
        if not email or "@" not in email:
            raise ValidationError(
                "Campo 'email' deve ser um e-mail valido.", details={"email": "E-mail invalido."}
            )
        if papel_codigo not in PAPEIS_ORGANIZACAO:
            raise ValidationError(
                f"Papel '{papel_codigo}' invalido para vinculo de organizacao.",
                details={"papel": f"Use um de: {', '.join(PAPEIS_ORGANIZACAO)}."},
            )
        if papel_codigo == "ADMIN_ORGANIZACAO" and not _eh_admin_da_organizacao_ativa():
            raise AuthorizationError(
                "Somente o administrador da organizacao pode criar outro administrador."
            )

        existente = (
            db.session.execute(select(Usuario).where(func.lower(Usuario.email) == email))
            .scalars()
            .first()
        )
        if existente is not None:
            raise ConflictError(
                "Ja existe um usuario com esse e-mail.",
                details={"email": "E-mail ja cadastrado."},
            )

        senha_efetiva = senha or str(dados.get("senha") or "")
        if not senha_efetiva:
            raise ValidationError("Campo 'senha' e obrigatorio.", details={"senha": "Obrigatorio."})
        from app.services.auth_service import validar_forca_senha

        validar_forca_senha(senha_efetiva)

        usuario = Usuario(
            nome=nome,
            email=email,
            senha_hash=gerar_hash_senha(senha_efetiva),
            ativo=True,
            deve_trocar_senha=True,
        )
        db.session.add(usuario)
        db.session.flush()

        papel = _papel_por_codigo(papel_codigo)
        db.session.add(
            UsuarioOrganizacao(
                usuario_id=usuario.id,
                organizacao_id=organizacao_id,
                papel_id=papel.id,
                ativo=True,
            )
        )
        db.session.commit()
        return cls._serializar(usuario, organizacao_id)

    @classmethod
    def atualizar(cls, usuario_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        """Atualiza nome, e-mail e estado de um usuario da organizacao."""
        organizacao_id = _organizacao_ativa_id()
        vinculo = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo is None:
            raise NotFoundError("Usuario nao encontrado.")
        usuario = vinculo.usuario

        if "nome" in dados:
            nome = str(dados["nome"] or "").strip()
            if not nome:
                raise ValidationError(
                    "Campo 'nome' e obrigatorio.", details={"nome": "Obrigatorio."}
                )
            usuario.nome = nome
        if "email" in dados:
            email = str(dados["email"] or "").strip().lower()
            if not email or "@" not in email:
                raise ValidationError(
                    "Campo 'email' deve ser um e-mail valido.",
                    details={"email": "E-mail invalido."},
                )
            outro = (
                db.session.execute(
                    select(Usuario).where(
                        func.lower(Usuario.email) == email, Usuario.id != usuario.id
                    )
                )
                .scalars()
                .first()
            )
            if outro is not None:
                raise ConflictError(
                    "Ja existe um usuario com esse e-mail.",
                    details={"email": "E-mail ja cadastrado."},
                )
            usuario.email = email
        desativado = "ativo" in dados and not bool(dados["ativo"])
        if "ativo" in dados:
            ativo = bool(dados["ativo"])
            if not ativo:
                cls._impedir_ultimo_admin(usuario.id, organizacao_id)
                cls._desativar_vinculo(usuario.id, vinculo, organizacao_id)
            else:
                vinculo.ativo = True
                usuario.ativo = True
        if "papel" in dados:
            cls._atualizar_papel(vinculo, str(dados["papel"] or "").strip())

        if desativado:
            # Revoga as sessoes apenas quando o acesso foi encerrado de
            # vez (o vinculo com a organizacao desativada deixa de valer
            # por revalidacao, a cada requisicao).
            cls._revogar_sessoes_apos_desativacao(usuario.id, organizacao_id)
        db.session.commit()
        return cls._serializar(usuario, organizacao_id)

    @classmethod
    def alterar_senha(cls, usuario_id: str, senha: str) -> None:
        """Redefine a senha de um usuario da organizacao.

        A senha e uma credencial **global** (tabela `usuario`): a mesma senha
        vale em todas as organizacoes em que o usuario participa. Por isso a
        redefinicao e restrita:

        - so o administrador da organizacao (ou o da plataforma) redefine a
          senha de **terceiros** — um `GERENTE` nao pode tomar conta da conta
          de um administrador nem de um usuario compartilhado;
        - e recusada quando o usuario participa de **outra** organizacao: a
          credencial nao pode ser isolada por organizacao, e alterar a senha
          affectaria o acesso do usuario nos outros tenants.
        """
        organizacao_id = _organizacao_ativa_id()
        vinculo = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo is None:
            raise NotFoundError("Usuario nao encontrado.")
        if not _eh_admin_da_organizacao_ativa():
            raise AuthorizationError(
                "Somente o administrador da organizacao pode redefinir a senha de terceiros."
            )
        if not _eh_admin_plataforma() and cls._outras_organizacoes_ativas(
            usuario_id, organizacao_id
        ):
            raise ConflictError(
                "Este usuario participa de outra organizacao: a senha e global "
                "e nao pode ser redefinida isoladamente.",
                details={"organizacao_id": "Vinculo ativo em outra organizacao."},
            )
        from app.services.auth_service import validar_forca_senha

        validar_forca_senha(senha)
        vinculo.usuario.senha_hash = gerar_hash_senha(senha)
        vinculo.usuario.deve_trocar_senha = True
        # A senha e uma credencial **global**: todas as sessoes do usuario
        # sao revogadas na mesma transacao da redefinicao.
        from app.auth.sessoes import revogar_sessoes_do_usuario

        revogar_sessoes_do_usuario(usuario_id)
        db.session.commit()

    @classmethod
    def desativar(cls, usuario_id: str) -> None:
        """Desativa o vinculo do usuario com a organizacao ativa.

        A desativacao e **por organizacao**: um usuario que participa de
        varias organizacoes perde o acesso a esta, mas continua com as
        demais. As sessoes abertas nesta organizacao sao revogadas.
        """
        organizacao_id = _organizacao_ativa_id()
        vinculo = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo is None:
            raise NotFoundError("Usuario nao encontrado.")
        usuario = vinculo.usuario
        cls._impedir_ultimo_admin(usuario.id, organizacao_id)
        cls._desativar_vinculo(usuario.id, vinculo, organizacao_id)
        cls._revogar_sessoes_apos_desativacao(usuario.id, organizacao_id)
        db.session.commit()

    # ------------------------------------------------------------------
    # Vinculos de fazenda
    # ------------------------------------------------------------------
    @classmethod
    def listar_fazendas(cls, usuario_id: str) -> list[dict[str, Any]]:
        """Fazendas vinculadas ao usuario na organizacao ativa."""
        organizacao_id = _organizacao_ativa_id()
        vinculos = (
            db.session.execute(
                select(UsuarioFazenda).where(
                    UsuarioFazenda.usuario_id == usuario_id,
                    UsuarioFazenda.organizacao_id == organizacao_id,
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": vinculo.id,
                "fazenda_id": vinculo.fazenda_id,
                "fazenda_nome": vinculo.fazenda.nome,
                "papel": vinculo.papel.codigo,
                "ativo": vinculo.ativo,
            }
            for vinculo in vinculos
        ]

    @classmethod
    def vincular_fazenda(cls, usuario_id: str, dados: dict[str, Any]) -> dict[str, Any]:
        """Vincula (ou reativa) um usuario a uma fazenda da organizacao."""
        organizacao_id = _organizacao_ativa_id()
        vinculo_org = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo_org is None:
            raise NotFoundError("Usuario nao encontrado.")

        fazenda_id = str(dados.get("fazenda_id") or "").strip()
        papel_codigo = str(dados.get("papel") or "").strip()
        if papel_codigo not in PAPEIS_FAZENDA:
            raise ValidationError(
                f"Papel '{papel_codigo}' invalido para vinculo de fazenda.",
                details={"papel": f"Use um de: {', '.join(PAPEIS_FAZENDA)}."},
            )

        fazenda = db.session.execute(
            select(Fazenda).where(
                Fazenda.id == fazenda_id,
                Fazenda.organizacao_id == organizacao_id,
            )
        ).scalar_one_or_none()
        if fazenda is None:
            raise NotFoundError("Fazenda nao encontrada.")

        # Regra de nao ampliacao: um vinculo de fazenda concede **apenas**
        # permissoes de escopo FAZENDA (producao). Permissoes de escopo
        # ORGANIZACAO (usuarios, pedidos, pagamentos, documentos...) nunca
        # vem de um vinculo de fazenda — o vinculo apenas restringe o
        # alcance a uma fazenda e define o que se pode fazer nela.
        permissoes_fazenda = permissoes_do_papel(papel_codigo)
        excedente = permissoes_fazenda - PERMISSOES_FAZENDA
        if excedente:
            raise AuthorizationError(
                "O vinculo de fazenda nao pode conceder permissoes de escopo de organizacao.",
                details={
                    "papel": (
                        "Permissoes excedentes: "
                        f"{', '.join(sorted(excedente))}. "
                        "Use um papel de organizacao com alcance maior."
                    )
                },
            )

        papel = _papel_por_codigo(papel_codigo)
        vinculo = db.session.execute(
            select(UsuarioFazenda).where(
                UsuarioFazenda.usuario_id == usuario_id,
                UsuarioFazenda.fazenda_id == fazenda.id,
            )
        ).scalar_one_or_none()
        if vinculo is None:
            vinculo = UsuarioFazenda(
                usuario_id=usuario_id,
                organizacao_id=organizacao_id,
                fazenda_id=fazenda.id,
                papel_id=papel.id,
                ativo=True,
            )
            db.session.add(vinculo)
        else:
            vinculo.papel_id = papel.id
            vinculo.ativo = True
        db.session.commit()
        return {
            "id": vinculo.id,
            "fazenda_id": vinculo.fazenda_id,
            "fazenda_nome": fazenda.nome,
            "papel": vinculo.papel.codigo,
            "ativo": vinculo.ativo,
        }

    @classmethod
    def desvincular_fazenda(cls, usuario_id: str, fazenda_id: str) -> None:
        """Remove o vinculo do usuario com a fazenda."""
        organizacao_id = _organizacao_ativa_id()
        vinculo = db.session.execute(
            select(UsuarioFazenda).where(
                UsuarioFazenda.usuario_id == usuario_id,
                UsuarioFazenda.fazenda_id == fazenda_id,
                UsuarioFazenda.organizacao_id == organizacao_id,
            )
        ).scalar_one_or_none()
        if vinculo is None:
            raise NotFoundError("Vinculo de fazenda nao encontrado.")
        vinculo.ativo = False
        db.session.commit()

    # ------------------------------------------------------------------
    # Organizacoes (administracao da plataforma)
    # ------------------------------------------------------------------
    @classmethod
    def listar_organizacoes(cls) -> list[dict[str, Any]]:
        """Organizacoes cadastradas (apenas administrador da plataforma)."""
        if not _eh_admin_plataforma():
            raise AuthorizationError(
                "Apenas o administrador da plataforma pode listar organizacoes."
            )
        organizacoes = (
            db.session.execute(select(Organizacao).order_by(Organizacao.nome)).scalars().all()
        )
        return [
            {
                "id": organizacao.id,
                "nome": organizacao.nome,
                "slug": organizacao.slug,
                "documento": organizacao.documento,
                "ativo": organizacao.ativo,
            }
            for organizacao in organizacoes
        ]

    # ------------------------------------------------------------------
    # Auxiliares
    # ------------------------------------------------------------------
    @classmethod
    def _vinculo_organizacao(
        cls, usuario_id: str, organizacao_id: str
    ) -> UsuarioOrganizacao | None:
        return db.session.execute(
            select(UsuarioOrganizacao).where(
                UsuarioOrganizacao.usuario_id == usuario_id,
                UsuarioOrganizacao.organizacao_id == organizacao_id,
            )
        ).scalar_one_or_none()

    @classmethod
    def _atualizar_papel(cls, vinculo: UsuarioOrganizacao, papel_codigo: str) -> None:
        """Troca o papel do vinculo de organizacao (sem ampliacao)."""
        if papel_codigo not in PAPEIS_ORGANIZACAO:
            raise ValidationError(
                f"Papel '{papel_codigo}' invalido para vinculo de organizacao.",
                details={"papel": f"Use um de: {', '.join(PAPEIS_ORGANIZACAO)}."},
            )
        papel_atual = vinculo.papel.codigo
        # Somente quem **ja** e administrador da organizacao (ou o
        # administrador da plataforma) pode conceder esse papel. A
        # verificacao olha o papel *atual* do vinculo, e nao o id do
        # vinculo: assim ninguem se promove a si mesmo.
        if (
            papel_codigo == "ADMIN_ORGANIZACAO"
            and papel_atual != "ADMIN_ORGANIZACAO"
            and not _eh_admin_da_organizacao_ativa()
        ):
            raise AuthorizationError(
                "Somente o administrador da organizacao pode conceder esse papel."
            )
        if papel_atual == "ADMIN_ORGANIZACAO" and papel_codigo != "ADMIN_ORGANIZACAO":
            # Rebaixar um administrador tambem e ato de administrador: um
            # `GERENTE` nao pode remover o administrador da organizacao.
            if not _eh_admin_da_organizacao_ativa():
                raise AuthorizationError(
                    "Somente o administrador da organizacao pode alterar o papel "
                    "de um administrador."
                )
            cls._impedir_rebaixar_ultimo_admin(vinculo, papel_codigo)
        vinculo.papel_id = _papel_por_codigo(papel_codigo).id

    @classmethod
    def _revogar_sessoes_apos_desativacao(cls, usuario_id: str, organizacao_id: str) -> None:
        """Revoga as sessoes do usuario **apenas** quando o acesso foi encerrado.

        A desativacao e **por organizacao**: enquanto o usuario continuar
        participating de outra organizacao, as sessoes continuam valendo — o
        acesso a organizacao desativada e bloqueado pela revalidacao do
        vinculo, feita em **todas** as requisicoes
        (`app/auth/http.py::resolver_contexto`).

        Revogar as sessoes por organizacao exigiria saber em qual tenant a
        sessao esta sendo usada — informacao que a sessao guarda apenas como
        *dica* (`sessao.organizacao_ativa_id`, preenchida na emissao). Como
        uma sessao nao esta presa a um tenant, revogar "as sessoes da
        organizacao X" derrubaria tambem o acesso do usuario as outras
        organizacoes em que participa. Por isso a revogacao so acontece
        quando nao resta nenhum vinculo ativo — caso em que a conta global
        ja foi desativada e a sessao esta morta de qualquer forma.
        """
        from app.auth.sessoes import revogar_sessoes_do_usuario

        if cls._outras_organizacoes_ativas(usuario_id, organizacao_id):
            return
        revogar_sessoes_do_usuario(usuario_id)

    @classmethod
    def _desativar_vinculo(
        cls, usuario_id: str, vinculo: UsuarioOrganizacao, organizacao_id: str
    ) -> None:
        """Desativa o vinculo de organizacao (e os de fazenda da mesma org).

        O usuario **global** so e desativado quando nao participa de nenhuma
        outra organizacao: caso contrario, desativa-lo aqui tiraria o acesso
        dele aos outros tenants (escrita cross-tenant).
        """
        vinculo.ativo = False
        vinculos_fazenda = (
            db.session.execute(
                select(UsuarioFazenda).where(
                    UsuarioFazenda.usuario_id == usuario_id,
                    UsuarioFazenda.organizacao_id == organizacao_id,
                )
            )
            .scalars()
            .all()
        )
        for vinculo_fazenda in vinculos_fazenda:
            vinculo_fazenda.ativo = False
        if not cls._outras_organizacoes_ativas(usuario_id, organizacao_id):
            vinculo.usuario.ativo = False

    @classmethod
    def _outras_organizacoes_ativas(
        cls, usuario_id: str, organizacao_id: str
    ) -> list[UsuarioOrganizacao]:
        """Vinculos de organizacao ativos **alem** da organizacao informada."""
        return list(
            db.session.execute(
                select(UsuarioOrganizacao).where(
                    UsuarioOrganizacao.usuario_id == usuario_id,
                    UsuarioOrganizacao.organizacao_id != organizacao_id,
                    UsuarioOrganizacao.ativo.is_(True),
                )
            )
            .scalars()
            .all()
        )

    @classmethod
    def _contar_outros_admins(cls, usuario_id: str, organizacao_id: str) -> int:
        """Quantidade de administradores ativos ** alem do usuario informado."""
        vinculo = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo is None:
            return 0
        return int(
            db.session.execute(
                select(func.count())
                .select_from(UsuarioOrganizacao)
                .join(Usuario, Usuario.id == UsuarioOrganizacao.usuario_id)
                .where(
                    UsuarioOrganizacao.organizacao_id == organizacao_id,
                    UsuarioOrganizacao.ativo.is_(True),
                    Usuario.ativo.is_(True),
                    UsuarioOrganizacao.papel_id == vinculo.papel_id,
                    UsuarioOrganizacao.usuario_id != usuario_id,
                )
            ).scalar_one()
        )

    @classmethod
    def _bloquear_organizacao(cls, organizacao_id: str) -> None:
        """Bloqueia a linha da organizacao (`SELECT ... FOR UPDATE`).

        Serializa as alteracoes de administrador **dentro da mesma
        organizacao**: sem o lock, duas desativacoes simultaneas de
        administradores distintos leriao a mesma contagem e as duas
        passariam — a organizacao ficaria sem nenhum administrador ativo.

        O lock e dirigido (`FOR UPDATE OF organizacao`) para nao depender de
        joins do carregamento eager (o PostgreSQL recusa `FOR UPDATE` sem
        direcao quando a consulta tem `LEFT OUTER JOIN`).
        """
        db.session.execute(
            select(Organizacao)
            .where(Organizacao.id == organizacao_id)
            .with_for_update(of=Organizacao)
        )

    @classmethod
    def _impedir_ultimo_admin(cls, usuario_id: str, organizacao_id: str) -> None:
        """Impede que a organizacao fique sem administrador ativo."""
        vinculo = cls._vinculo_organizacao(usuario_id, organizacao_id)
        if vinculo is None or vinculo.papel.codigo != "ADMIN_ORGANIZACAO":
            return
        cls._bloquear_organizacao(organizacao_id)
        if not cls._contar_outros_admins(usuario_id, organizacao_id):
            raise ConflictError(
                "A organizacao precisa de ao menos um administrador ativo.",
                details={"papel": "Desative ou reative outro administrador antes."},
            )

    @classmethod
    def _impedir_rebaixar_ultimo_admin(cls, vinculo: UsuarioOrganizacao, papel_novo: str) -> None:
        """Impede que a troca de papel deixe a organizacao sem administrador."""
        if vinculo.papel.codigo != "ADMIN_ORGANIZACAO" or papel_novo == "ADMIN_ORGANIZACAO":
            return
        cls._bloquear_organizacao(vinculo.organizacao_id)
        if not cls._contar_outros_admins(vinculo.usuario_id, vinculo.organizacao_id):
            raise ConflictError(
                "A organizacao precisa de ao menos um administrador ativo.",
                details={"papel": "Conceda ADMIN_ORGANIZACAO a outro usuario antes."},
            )

    @classmethod
    def _serializar(cls, usuario: Usuario, organizacao_id: str) -> dict[str, Any]:
        """Payload publico de um usuario (nunca inclui a senha)."""
        vinculo = cls._vinculo_organizacao(usuario.id, organizacao_id)
        vinculos_fazenda = (
            db.session.execute(
                select(UsuarioFazenda).where(
                    UsuarioFazenda.usuario_id == usuario.id,
                    UsuarioFazenda.organizacao_id == organizacao_id,
                    UsuarioFazenda.ativo.is_(True),
                )
            )
            .scalars()
            .all()
        )
        vinculo_plataforma = db.session.execute(
            select(UsuarioPlataforma).where(UsuarioPlataforma.usuario_id == usuario.id)
        ).scalar_one_or_none()
        return {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "ativo": usuario.ativo,
            "deve_trocar_senha": usuario.deve_trocar_senha,
            "ultimo_login_em": (
                usuario.ultimo_login_em.isoformat() if usuario.ultimo_login_em else None
            ),
            "created_at": usuario.created_at.isoformat() if usuario.created_at else None,
            "papel": vinculo.papel.codigo if vinculo is not None else None,
            "papel_nome": vinculo.papel.nome if vinculo is not None else None,
            "escopo_total_fazendas": (
                vinculo.papel.codigo in PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS
                if vinculo is not None
                else False
            ),
            "eh_admin_plataforma": (
                vinculo_plataforma is not None
                and vinculo_plataforma.ativo
                and vinculo_plataforma.papel.codigo == "ADMIN_PLATAFORMA"
            ),
            "fazendas": [
                {
                    "id": item.id,
                    "fazenda_id": item.fazenda_id,
                    "fazenda_nome": item.fazenda.nome,
                    "papel": item.papel.codigo,
                }
                for item in vinculos_fazenda
            ],
        }


def papel_e_de_fazenda(codigo: str) -> bool:
    """Indica se o codigo e um papel de nivel fazenda."""
    return eh_papel_de_fazenda(codigo)
