import type { Metadata } from 'next';
import './globals.css';
import { ToastProvider } from '@/components/ui/Toast';

export const metadata: Metadata = {
  title: {
    default: 'Exportacate — Gestão de Exportação de Abacates',
    template: '%s | Exportacate',
  },
  description:
    'Sistema de gestão para exportação de abacates: do pomar ao pagamento (colheita, inspeção, embalagem, embarque, documentos e pagamento).',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body className="bg-gray-50 text-gray-900 antialiased">
        <ToastProvider>{children}</ToastProvider>
      </body>
    </html>
  );
}
