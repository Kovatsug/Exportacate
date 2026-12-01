"""Servico de atribuicoes de inspecao.

A atribuicao e a **tarefa pendente** ("quem deve inspecionar este lote?");
a inspecao e o **resultado registrado** ("o que efetivamente aconteceu?").
Os dois eixos sao deliberately separados:

- `InspecaoAtribuicao.responsavel_id` -> usuario responsavel pela realizacao;
- `InspecaoAtribuicao.atribuida_por_id` -> usuario que fez a atribuicao;
- `InspecaoQualidade.inspetor_id` -> funcionario que registrou a inspecao.

Regras:

- so quem tem `inspecoes:atribuir` cria atribuicoes;
- o responsavel deve ter acesso a organizacao (e, quando a atribuicao e de
  uma fazenda especifica, vinculo com ela);
- uma atribuicao pendente nao pode ser concluida duas vezes;
- concluir a atribuicao e opcionalmente registrar a inspecao correspondente.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult

from app import db
from app.auth.escopo import buscar_escopado
from app.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.models import (
    InspecaoAtribuicao,
    LoteColheita,
    Usuario,
    UsuarioFazenda,
    UsuarioOrganizacao,
)
from app.models.enums import StatusAtribuicao


def _agora() -> datetime:
    return datetime.now(UTC)


def _parse_data(valor: Any, campo: str) -> date | None:
    """Converte um valor JSON em `date` (aceita `YYYY-MM-DD`).

    A API recebe JSON: as datas chegam como **texto**. Aceitar tambem um
    objeto `date` (chamadas internas) evita duplicar a conversao.
    """
    if valor is None or valor == "":
        return None
    if isinstance(valor, date) and not isinstance(valor, datetime):
        return valor
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, str):
        try:
            return date.fromisoformat(valor.strip())
        except ValueError as erro:
            raise ValidationError(
                f"Campo '{campo}' deve ser uma data valida (YYYY-MM-DD).",
                details={campo: "Data invalida."},
            ) from erro
    raise ValidationError(
        f"Campo '{campo}' deve ser uma data valida (YYYY-MM-DD).",
        details={campo: "Data invalida."},
    )


class InspecaoAtribuicaoService:
    """Regras de negocio das atribuicoes de inspecao."""

    model = InspecaoAtribuicao

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @classmethod
    def listar(
        cls,
        *,
        lote_id: str | None = None,
        responsavel_id: str | None = None,
        status: str | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        """Lista as atribuicoes visiveis ao usuario."""
        from app.auth.contexto import contexto_atual, id_organizacao

        contexto = contexto_atual()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")

        consulta = select(InspecaoAtribuicao).where(
            InspecaoAtribuicao.organizacao_id == id_organizacao(contexto)
        )
        if contexto.fazendas_visiveis is not None:
            if not contexto.fazendas_visiveis:
                consulta = consulta.where(InspecaoAtribuicao.id.is_(None))
            else:
                consulta = consulta.where(
                    InspecaoAtribuicao.lote_id.in_(
                        _ids_lotes_por_fazenda(contexto.fazendas_visiveis)
                    )
                )
        if lote_id:
            consulta = consulta.where(InspecaoAtribuicao.lote_id == lote_id.strip())
        if responsavel_id:
            consulta = consulta.where(InspecaoAtribuicao.responsavel_id == responsavel_id.strip())
        if status:
            consulta = consulta.where(InspecaoAtribuicao.status == status)

        total = db.session.execute(
            select(func.count()).select_from(consulta.subquery())
        ).scalar_one()
        itens = (
            db.session.execute(
                consulta.order_by(InspecaoAtribuicao.created_at.desc())
                .limit(per_page)
                .offset((page - 1) * per_page)
            )
            .scalars()
            .all()
        )
        total_pages = (total + per_page - 1) // per_page if per_page else 0
        return (
            [cls._serializar(item) for item in itens],
            {
                "page": page,
                "per_page": per_page,
                "total": int(total),
                "total_pages": int(total_pages),
            },
        )

    @classmethod
    def obter(cls, atribuicao_id: str) -> dict[str, Any]:
        """Detalhe de uma atribuicao."""
        from app.auth.contexto import contexto_atual, id_organizacao

        contexto = contexto_atual()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")
        atribuicao = db.session.execute(
            select(InspecaoAtribuicao).where(
                InspecaoAtribuicao.id == atribuicao_id,
                InspecaoAtribuicao.organizacao_id == id_organizacao(contexto),
            )
        ).scalar_one_or_none()
        if atribuicao is None:
            raise NotFoundError("Atribuicao nao encontrada.")
        return cls._serializar(atribuicao)

    @classmethod
    def listar_responsaveis(cls, lote_id: str | None = None) -> list[dict[str, Any]]:
        """Usuarios que podem ser responsaveis por uma atribuicao.

        Quem pode **atribuir** (papel de fazenda, por exemplo) nem sempre tem
        `usuarios:ler`: por isso esta listagem nao exige a permissao de gestao
        de usuarios e devolve apenas o minimo necessario para escolher o
        responsavel (id, nome, papel e fazendas vinculadas) — **sem e-mail**,
        para nao expor a dados de contato de quem nao administra usuarios.

        Quando `lote_id` e informado, so entram os responsaveis aptos para
        aquele lote: quem tem alcance total de fazendas ou quem tem vinculo
        ativo com a fazenda do lote.
        """
        from app.auth.contexto import contexto_atual, id_organizacao
        from app.auth.permissions import PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS

        contexto = contexto_atual()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")
        organizacao_id = id_organizacao(contexto)

        fazenda_do_lote: str | None = None
        if lote_id:
            lote = buscar_escopado(LoteColheita, lote_id.strip())
            if lote is None:
                raise NotFoundError("Lote nao encontrado.")
            fazenda_do_lote = lote.pomar.fazenda_id if lote.pomar is not None else None

        vinculos = (
            db.session.execute(
                select(UsuarioOrganizacao)
                .join(Usuario, Usuario.id == UsuarioOrganizacao.usuario_id)
                .where(
                    UsuarioOrganizacao.organizacao_id == organizacao_id,
                    UsuarioOrganizacao.ativo.is_(True),
                    Usuario.ativo.is_(True),
                )
                .order_by(Usuario.nome)
            )
            .scalars()
            .all()
        )

        responsaveis: list[dict[str, Any]] = []
        for vinculo in vinculos:
            usuario = vinculo.usuario
            alcance_total = vinculo.papel.codigo in PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS
            fazendas = (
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
            if not alcance_total:
                if fazenda_do_lote is None:
                    # Sem lote informado: basta ter algum vinculo de fazenda.
                    if not fazendas:
                        continue
                elif not any(item.fazenda_id == fazenda_do_lote for item in fazendas):
                    continue
            responsaveis.append(
                {
                    "id": usuario.id,
                    "nome": usuario.nome,
                    "papel": vinculo.papel.codigo,
                    "escopo_total_fazendas": alcance_total,
                    "fazendas": [
                        {"fazenda_id": item.fazenda_id, "fazenda_nome": item.fazenda.nome}
                        for item in fazendas
                    ],
                }
            )
        return responsaveis

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------
    @classmethod
    def criar(cls, dados: dict[str, Any]) -> dict[str, Any]:
        """Cria uma atribuicao de inspecao."""
        from app.auth.contexto import contexto_atual, id_organizacao

        contexto = contexto_atual()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")

        lote_id = str(dados.get("lote_id") or "").strip()
        responsavel_id = str(dados.get("responsavel_id") or "").strip()
        if not lote_id:
            raise ValidationError(
                "Campo 'lote_id' e obrigatorio.", details={"lote_id": "Obrigatorio."}
            )
        if not responsavel_id:
            raise ValidationError(
                "Campo 'responsavel_id' e obrigatorio.",
                details={"responsavel_id": "Obrigatorio."},
            )

        lote = buscar_escopado(LoteColheita, lote_id)
        if lote is None:
            raise NotFoundError("Lote nao encontrado.")

        responsavel = cls._validar_responsavel(responsavel_id, lote)

        existente = db.session.execute(
            select(InspecaoAtribuicao).where(
                InspecaoAtribuicao.lote_id == lote.id,
                InspecaoAtribuicao.responsavel_id == responsavel.id,
            )
        ).scalar_one_or_none()
        if existente is not None:
            raise ConflictError(
                "Ja existe uma atribuicao deste lote para este responsavel.",
                details={"lote_id": "Atribuicao ja registrada."},
            )

        prazo = _parse_data(dados.get("prazo"), "prazo")

        atribuicao = InspecaoAtribuicao(
            organizacao_id=id_organizacao(contexto),
            lote_id=lote.id,
            responsavel_id=responsavel.id,
            atribuida_por_id=contexto.usuario.id,
            status=StatusAtribuicao.PENDENTE,
            prazo=prazo,
            observacoes=dados.get("observacoes"),
        )
        db.session.add(atribuicao)
        db.session.commit()
        return cls._serializar(atribuicao)

    @classmethod
    def concluir(cls, atribuicao_id: str, dados: dict[str, Any] | None = None) -> dict[str, Any]:
        """Conclui a atribuicao (registrando a inspecao, se informado).

        A conclusao e **condicional** (`UPDATE ... WHERE status = PENDENTE`):
        dois "cliques" simultaneos em concluir (ou um retry de rede) nao
        podem concluir a mesma atribuicao duas vezes — a segunda tentativa
        recebe 409, em vez de sobrescrever a conclusao ja registrada.
        """
        from app.auth.contexto import contexto_atual, id_organizacao

        contexto = contexto_atual()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")
        dados = dados or {}

        atribuicao = db.session.execute(
            select(InspecaoAtribuicao).where(
                InspecaoAtribuicao.id == atribuicao_id,
                InspecaoAtribuicao.organizacao_id == id_organizacao(contexto),
            )
        ).scalar_one_or_none()
        if atribuicao is None:
            raise NotFoundError("Atribuicao nao encontrada.")
        if atribuicao.status is not StatusAtribuicao.PENDENTE:
            raise ConflictError(
                "A atribuicao ja foi concluida ou cancelada.",
                details={"status": atribuicao.status.value},
            )
        if (
            atribuicao.responsavel_id != contexto.usuario.id
            and "inspecoes:gerenciar" not in contexto.permissoes
        ):
            raise AuthorizationError(
                "Somente o responsavel da atribuicao pode concluir esta tarefa."
            )

        valores: dict[str, Any] = {
            "status": StatusAtribuicao.CONCLUIDA,
            "conclusao_em": _agora(),
        }

        inspecao_id = dados.get("inspecao_id")
        if inspecao_id:
            from app.models import InspecaoQualidade

            inspecao = db.session.execute(
                select(InspecaoQualidade).where(
                    InspecaoQualidade.id == inspecao_id,
                    InspecaoQualidade.organizacao_id == id_organizacao(contexto),
                )
            ).scalar_one_or_none()
            if inspecao is None:
                raise NotFoundError("Inspecao nao encontrada.")
            if inspecao.lote_id != atribuicao.lote_id:
                raise ValidationError(
                    "A inspecao informada pertence a outro lote.",
                    details={"inspecao_id": "Lote divergente."},
                )
            valores["inspecao_id"] = inspecao.id

        resultado = cast(
            "CursorResult[Any]",
            db.session.execute(
                update(InspecaoAtribuicao)
                .where(
                    InspecaoAtribuicao.id == atribuicao.id,
                    InspecaoAtribuicao.organizacao_id == id_organizacao(contexto),
                    InspecaoAtribuicao.status == StatusAtribuicao.PENDENTE,
                )
                .values(**valores)
                .execution_options(synchronize_session=False)
            ),
        )
        if resultado.rowcount == 0:
            raise ConflictError(
                "A atribuicao ja foi concluida ou cancelada.",
                details={"status": StatusAtribuicao.PENDENTE.value},
            )
        db.session.commit()
        return cls._serializar(atribuicao)

    @classmethod
    def cancelar(cls, atribuicao_id: str, motivo: str | None = None) -> dict[str, Any]:
        """Cancela uma atribuicao pendente.

        O cancelamento e **condicional** (`UPDATE ... WHERE status =
        PENDENTE`): um cancelamento concorrente com a conclusao nao pode
        sobrescrever o resultado ja registrado.
        """
        from app.auth.contexto import contexto_atual, id_organizacao

        contexto = contexto_atual()
        if contexto.organizacao is None:
            raise AuthorizationError("Organizacao ativa nao informada.")
        atribuicao = db.session.execute(
            select(InspecaoAtribuicao).where(
                InspecaoAtribuicao.id == atribuicao_id,
                InspecaoAtribuicao.organizacao_id == id_organizacao(contexto),
            )
        ).scalar_one_or_none()
        if atribuicao is None:
            raise NotFoundError("Atribuicao nao encontrada.")
        if atribuicao.status is not StatusAtribuicao.PENDENTE:
            raise ConflictError(
                "Somente atribuicoes pendentes podem ser canceladas.",
                details={"status": atribuicao.status.value},
            )
        valores: dict[str, Any] = {
            "status": StatusAtribuicao.CANCELADA,
            "conclusao_em": _agora(),
        }
        if motivo:
            valores["observacoes"] = f"{atribuicao.observacoes or ''}\nCancelado: {motivo}".strip()
        resultado = cast(
            "CursorResult[Any]",
            db.session.execute(
                update(InspecaoAtribuicao)
                .where(
                    InspecaoAtribuicao.id == atribuicao.id,
                    InspecaoAtribuicao.organizacao_id == id_organizacao(contexto),
                    InspecaoAtribuicao.status == StatusAtribuicao.PENDENTE,
                )
                .values(**valores)
                .execution_options(synchronize_session=False)
            ),
        )
        if resultado.rowcount == 0:
            raise ConflictError(
                "Somente atribuicoes pendentes podem ser canceladas.",
                details={"status": StatusAtribuicao.PENDENTE.value},
            )
        db.session.commit()
        return cls._serializar(atribuicao)

    # ------------------------------------------------------------------
    # Auxiliares
    # ------------------------------------------------------------------
    @classmethod
    def _validar_responsavel(cls, usuario_id: str, lote: LoteColheita) -> Usuario:
        """Valida que o responsavel pertence a organizacao ativa."""
        usuario = db.session.execute(
            select(Usuario).where(Usuario.id == usuario_id, Usuario.ativo.is_(True))
        ).scalar_one_or_none()
        if usuario is None:
            raise NotFoundError("Usuario responsavel nao encontrado.")

        vinculo_org = db.session.execute(
            select(UsuarioOrganizacao).where(
                UsuarioOrganizacao.usuario_id == usuario.id,
                UsuarioOrganizacao.organizacao_id == lote.organizacao_id,
                UsuarioOrganizacao.ativo.is_(True),
            )
        ).scalar_one_or_none()
        if vinculo_org is None:
            raise AuthorizationError(
                "O responsavel nao pertence a organizacao do lote.",
                details={"responsavel_id": "Sem vinculo na organizacao."},
            )

        # Se o usuario nao tem alcance total de fazendas, precisa de vinculo
        # com a fazenda do lote.
        from app.auth.permissions import PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS

        if vinculo_org.papel.codigo not in PAPEIS_COM_ALCANCE_TOTAL_DE_FAZENDAS:
            fazenda_id = lote.pomar.fazenda_id if lote.pomar is not None else None
            vinculo_fazenda = db.session.execute(
                select(UsuarioFazenda).where(
                    UsuarioFazenda.usuario_id == usuario.id,
                    UsuarioFazenda.fazenda_id == fazenda_id,
                    UsuarioFazenda.organizacao_id == lote.organizacao_id,
                    UsuarioFazenda.ativo.is_(True),
                )
            ).scalar_one_or_none()
            if vinculo_fazenda is None:
                raise AuthorizationError(
                    "O responsavel nao tem acesso a fazenda do lote.",
                    details={"responsavel_id": "Sem vinculo com a fazenda."},
                )
        return usuario

    @classmethod
    def _serializar(cls, atribuicao: InspecaoAtribuicao) -> dict[str, Any]:
        """Payload publico de uma atribuicao."""
        return {
            "id": atribuicao.id,
            "organizacao_id": atribuicao.organizacao_id,
            "lote_id": atribuicao.lote_id,
            "responsavel_id": atribuicao.responsavel_id,
            "responsavel_nome": (
                atribuicao.responsavel.nome if atribuicao.responsavel is not None else None
            ),
            "atribuida_por_id": atribuicao.atribuida_por_id,
            "atribuida_por_nome": (
                atribuicao.atribuida_por.nome if atribuicao.atribuida_por is not None else None
            ),
            "status": atribuicao.status.value,
            "prazo": atribuicao.prazo.isoformat() if atribuicao.prazo else None,
            "conclusao_em": (
                atribuicao.conclusao_em.isoformat() if atribuicao.conclusao_em else None
            ),
            "inspecao_id": atribuicao.inspecao_id,
            "observacoes": atribuicao.observacoes,
            "created_at": (atribuicao.created_at.isoformat() if atribuicao.created_at else None),
        }


def _ids_lotes_por_fazenda(fazenda_ids: frozenset[str]) -> Any:
    """Subquery com os ids dos lotes que pertencem as fazendas indicadas."""
    from app.models import Pomar

    return (
        select(LoteColheita.id)
        .join(Pomar, LoteColheita.pomar_id == Pomar.id)
        .where(Pomar.fazenda_id.in_(fazenda_ids))
        .scalar_subquery()
    )
