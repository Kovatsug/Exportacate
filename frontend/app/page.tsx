import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';

const COOKIE_SESSAO = 'exportacate_sessao';

/** A raiz depende da sessao: nunca e gerada estaticamente. */
export const dynamic = 'force-dynamic';

export default function Home() {
  const token = cookies().get(COOKIE_SESSAO)?.value;
  redirect(token ? '/dashboard' : '/login');
}
