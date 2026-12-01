'use client';

/**
 * Hook de acesso ao contexto de autenticacao.
 *
 * Reexporta o hook e os tipos para que as telas importem de um unico lugar.
 */

export { useAuth } from '@/contexts/AuthContext';
export type { AuthContextValue } from '@/contexts/AuthContext';
