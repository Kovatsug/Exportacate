/**
 * Tipos do dominio Exportacate.
 *
 * Espelham o contrato REST documentado em `docs/API.md`.
 * Qualquer mudanca no backend deve ser refletida aqui.
 */

export type UUID = string;

/* ------------------------------------------------------------------ */
/* Enumeracoes                                                         */
/* ------------------------------------------------------------------ */

export const ResultadoInspecao = {
  APROVADO: 'APROVADO',
  REPROVADO: 'REPROVADO',
} as const;
export type ResultadoInspecao = (typeof ResultadoInspecao)[keyof typeof ResultadoInspecao];

export const StatusEmbarque = {
  PREPARACAO: 'PREPARACAO',
  EM_TRANSITO: 'EM_TRANSITO',
  ENTREGUE: 'ENTREGUE',
  CANCELADO: 'CANCELADO',
} as const;
export type StatusEmbarque = (typeof StatusEmbarque)[keyof typeof StatusEmbarque];

export const StatusPagamento = {
  PENDENTE: 'PENDENTE',
  PAGO: 'PAGO',
  ATRASADO: 'ATRASADO',
} as const;
export type StatusPagamento = (typeof StatusPagamento)[keyof typeof StatusPagamento];

export const CargoFuncionario = {
  INSPECTOR: 'INSPECTOR',
  RESPONSAVEL_EMBARQUE: 'RESPONSAVEL_EMBARQUE',
  OUTRO: 'OUTRO',
} as const;
export type CargoFuncionario = (typeof CargoFuncionario)[keyof typeof CargoFuncionario];

export const TipoEmbalagem = {
  CAIXA: 'CAIXA',
  PALETE: 'PALETE',
} as const;
export type TipoEmbalagem = (typeof TipoEmbalagem)[keyof typeof TipoEmbalagem];

export const TipoDocumentoExportacao = {
  CERTIFICADO_FITOSSANITARIO: 'CERTIFICADO_FITOSSANITARIO',
  INVOICE: 'INVOICE',
  NOTA_FISCAL: 'NOTA_FISCAL',
} as const;
export type TipoDocumentoExportacao =
  (typeof TipoDocumentoExportacao)[keyof typeof TipoDocumentoExportacao];

export const StatusQualidade = {
  APROVADO: 'APROVADO',
  REPROVADO: 'REPROVADO',
  NAO_INSPECIONADO: 'NAO_INSPECIONADO',
} as const;
export type StatusQualidade = (typeof StatusQualidade)[keyof typeof StatusQualidade];

/* ------------------------------------------------------------------ */
/* Envelope da API                                                     */
/* ------------------------------------------------------------------ */

export interface ApiResponse<T> {
  data: T;
}

export interface PageMeta {
  page: number;
  per_page: number;
  total: number;
  total_pages: number;
}

export interface Paginated<T> extends ApiResponse<T[]> {
  meta: PageMeta;
}

export interface ApiErrorPayload {
  error: {
    code: string;
    message: string;
    details?: Record<string, string>;
  };
}

/* ------------------------------------------------------------------ */
/* Entidades                                                           */
/* ------------------------------------------------------------------ */

export interface Fazenda {
  id: UUID;
  nome: string;
  localizacao: string;
  produtor_responsavel: string;
  created_at: string | null;
  updated_at: string | null;
  pomares_count?: number;
  lotes_count?: number;
}

export interface Pomar {
  id: UUID;
  fazenda_id: UUID;
  fazenda_nome?: string | null;
  variedade: string;
  area_hectares: number;
  created_at: string | null;
  updated_at: string | null;
  lotes_count?: number;
}

export interface LoteColheita {
  id: UUID;
  pomar_id: UUID;
  pomar_variedade?: string | null;
  fazenda_id?: string | null;
  fazenda_nome?: string | null;
  data_colheita: string;
  quantidade_kg: number;
  variedade: string;
  status_qualidade: StatusQualidade | string;
  quantidade_embalada_kg?: number;
  quantidade_disponivel_kg?: number;
  inspecoes_count?: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface InspecaoQualidade {
  id: UUID;
  lote_id: UUID;
  inspetor_id: UUID;
  inspetor_nome?: string | null;
  classificacao: string;
  percentual_defeitos: number;
  resultado: ResultadoInspecao | string;
  observacoes: string | null;
  data_inspecao: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface LoteEmbalagem {
  lote_id: UUID;
  quantidade_kg: number;
}

export interface Embalagem {
  id: UUID;
  embarque_id: UUID;
  tipo: TipoEmbalagem | string;
  peso_total_kg: number;
  quantidade_unidades: number | null;
  lotes?: LoteEmbalagem[];
  rastreabilidade?: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface PedidoEmbarque {
  pedido_id: UUID;
  quantidade_atendida_kg: number;
}

export interface Embarque {
  id: UUID;
  data_saida: string;
  data_prevista_chegada: string | null;
  transportadora: string;
  navio_rota: string | null;
  status: StatusEmbarque | string;
  observacoes: string | null;
  responsavel_id: UUID;
  responsavel_nome?: string | null;
  peso_total_kg?: number;
  embalagens_count?: number;
  documentos_count?: number;
  pedidos?: PedidoEmbarque[];
  created_at: string | null;
  updated_at: string | null;
}

export interface ClienteImportador {
  id: UUID;
  nome: string;
  pais: string;
  contato_nome: string | null;
  contato_email: string | null;
  contato_telefone: string | null;
  endereco: string | null;
  pedidos_count?: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface Pagamento {
  id: UUID;
  pedido_id: UUID;
  valor: number;
  data_pagamento: string | null;
  data_vencimento: string;
  status: StatusPagamento | string;
  forma_pagamento: string | null;
  observacoes: string | null;
  dias_atraso?: number;
  atrasado?: boolean;
  valor_total_pedido?: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface Pedido {
  id: UUID;
  cliente_id: UUID;
  cliente_nome?: string | null;
  quantidade_solicitada_kg: number;
  preco_acordado_por_kg: number;
  valor_total: number;
  prazo_entrega: string;
  quantidade_atendida_kg?: number;
  saldo_kg?: number;
  embarques_count?: number;
  pagamento?: Pagamento | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface DocumentoExportacao {
  id: UUID;
  embarque_id: UUID;
  tipo: TipoDocumentoExportacao | string;
  numero: string;
  data_emissao: string;
  data_validade: string | null;
  arquivo_url: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface Funcionario {
  id: UUID;
  nome: string;
  cargo: CargoFuncionario | string;
  email: string | null;
  telefone: string | null;
  inspecoes_count?: number;
  embarques_count?: number;
  created_at: string | null;
  updated_at: string | null;
}

/* ------------------------------------------------------------------ */
/* Autenticacao e acesso (multi-tenant / RBAC)                         */
/* ------------------------------------------------------------------ */

export interface UsuarioSessao {
  id: UUID;
  nome: string;
  email: string;
  ativo?: boolean;
  deve_trocar_senha: boolean;
  ultimo_login_em: string | null;
}

export interface OrganizacaoResumo {
  id: UUID;
  nome: string;
  slug: string;
}

/** Payload de `GET /api/organizacoes` (administrador da plataforma). */
export interface OrganizacaoPlataforma extends OrganizacaoResumo {
  documento: string | null;
  ativo: boolean;
}

/** Payload de `GET /api/auth/me`. */
export interface ContextoSessao {
  usuario: UsuarioSessao;
  organizacao_ativa: OrganizacaoResumo | null;
  organizacoes: OrganizacaoResumo[];
  eh_admin_plataforma: boolean;
  permissoes: string[];
  /** `null` significa alcance total de fazendas. */
  fazendas: string[] | null;
}

/** Payload de `POST /api/auth/login` (sem o token, guardado em cookie HttpOnly). */
export interface LoginResultado {
  usuario: UsuarioSessao;
  cookie: string;
}

export interface MensagemOperacao {
  mensagem: string;
}

export interface RecuperarSenhaResultado {
  mensagem: string;
  /** Exposto apenas em desenvolvimento (flag do backend). */
  token: string | null;
}

export interface RedefinirSenhaResultado {
  mensagem: string;
  usuario: UsuarioSessao;
}

/* ------------------------------------------------------------------ */
/* Usuarios, papeis e vinculos                                         */
/* ------------------------------------------------------------------ */

export interface Papel {
  codigo: string;
  nome: string;
  nivel: number;
  escopo: string;
  descricao: string;
  permissoes: string[];
}

export interface VinculoFazenda {
  id: UUID;
  fazenda_id: UUID;
  fazenda_nome: string;
  papel: string;
  ativo?: boolean;
}

export interface Usuario {
  id: UUID;
  nome: string;
  email: string;
  ativo: boolean;
  deve_trocar_senha: boolean;
  ultimo_login_em: string | null;
  created_at: string | null;
  papel: string | null;
  papel_nome: string | null;
  escopo_total_fazendas: boolean;
  eh_admin_plataforma: boolean;
  fazendas: VinculoFazenda[];
}

/* ------------------------------------------------------------------ */
/* Atribuicoes de inspecao                                             */
/* ------------------------------------------------------------------ */

export interface AtribuicaoInspecao {
  id: UUID;
  organizacao_id: UUID;
  lote_id: UUID;
  responsavel_id: UUID;
  responsavel_nome: string | null;
  atribuida_por_id: UUID;
  atribuida_por_nome: string | null;
  status: string;
  prazo: string | null;
  conclusao_em: string | null;
  inspecao_id: UUID | null;
  observacoes: string | null;
  created_at: string | null;
}

/** Payload de `GET /api/atribuicoes/responsaveis`. */
export interface ResponsavelAtribuicao {
  id: UUID;
  nome: string;
  email: string;
  papel: string;
  escopo_total_fazendas: boolean;
  fazendas: { fazenda_id: UUID; fazenda_nome: string }[];
}

/* ------------------------------------------------------------------ */
/* Dashboard                                                           */
/* ------------------------------------------------------------------ */

export interface DashboardResumo {
  producao: {
    total_lotes: number;
    quantidade_colhida_kg: number;
    lotes_aprovados: number;
    lotes_reprovados: number;
    quantidade_aprovada_kg: number;
  };
  embalagem: {
    quantidade_embalada_kg: number;
    quantidade_disponivel_kg: number;
  };
  pedidos: {
    total: number;
    em_andamento: number;
    atendidos: number;
    valor_total_usd: number;
  };
  embarques: {
    total: number;
    pendentes: number;
    em_transito: number;
    entregues: number;
    cancelados: number;
  };
  documentacao: {
    total: number;
    embarques_sem_documentacao: number;
  };
  pagamentos: {
    total: number;
    pendentes: number;
    atrasados: number;
    pagos: number;
    valor_pendente_usd: number;
  };
}

export interface DashboardPomar {
  pomar_id: UUID;
  variedade: string;
  area_hectares: number;
  total_lotes: number;
  quantidade_colhida_kg: number;
  lotes_aprovados: number;
}

export interface DashboardProducao {
  fazenda_id: UUID;
  fazenda_nome: string;
  total_pomares: number;
  total_lotes: number;
  quantidade_colhida_kg: number;
  lotes_aprovados: number;
  lotes_reprovados: number;
  quantidade_embalada_kg: number;
  quantidade_disponivel_kg: number;
  pomares: DashboardPomar[];
}

export interface DashboardPedido {
  pedido_id: UUID;
  cliente_id: UUID;
  cliente_nome: string | null;
  quantidade_solicitada_kg: number;
  quantidade_atendida_kg: number;
  saldo_kg: number;
  preco_acordado_por_kg: number;
  valor_total_usd: number;
  prazo_entrega: string;
  situacao: 'ATENDIDO' | 'EM_ANDAMENTO' | string;
  dias_para_prazo: number;
}

export interface DashboardEmbarque {
  embarque_id: UUID;
  status: StatusEmbarque | string;
  data_saida: string;
  data_prevista_chegada: string | null;
  transportadora: string;
  navio_rota: string | null;
  peso_total_kg: number;
  documentos_count: number;
}

export interface DashboardEmbarques {
  contagem: {
    total: number;
    pendentes: number;
    em_transito: number;
    entregues: number;
    cancelados: number;
  };
  embarques: DashboardEmbarque[];
}

export interface DashboardPagamento {
  pagamento_id: UUID;
  pedido_id: UUID;
  cliente_nome: string | null;
  valor: number;
  status: StatusPagamento | string;
  data_vencimento: string;
  data_pagamento: string | null;
  dias_atraso: number;
  atrasado: boolean;
}

export interface DashboardPagamentos {
  contagem: {
    total: number;
    pendentes: number;
    atrasados: number;
    pagos: number;
  };
  valor_pendente_usd: number;
  valor_pago_usd: number;
  pagamentos: DashboardPagamento[];
}
