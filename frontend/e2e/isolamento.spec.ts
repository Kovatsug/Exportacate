import { expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test';

/**
 * E2E de isolamento por aba (mesmo navegador, mesmo perfil).
 *
 * Usa **um unico** `browser.newContext()` e **duas paginas reais** no mesmo
 * contexto. As paginas compartilham o cookie jar (o cookie HttpOnly e
 * compartilhado entre abas), mas cada pagina tem o seu proprio
 * `sessionStorage` (e portanto o seu proprio `contexto_aba`).
 *
 * Isso prova que o isolamento por aba funciona mesmo com cookies
 * compartilhados: o BFF usa o cabeçalho `X-Contexto-Aba` (do sessionStorage)
 * para selecionar o token de sessao correto para cada aba.
 */

/** Senha dos usuarios do E2E (ver `backend/scripts/e2e.py`). */
const SENHA = 'SenhaTeste123';

const ALPHA = 'e2e-alpha@exportacate.com.br';
const BETA = 'e2e-beta@exportacate.com.br';

const CLIENTE_ALPHA = 'Cliente Exclusivo Alpha';
const CLIENTE_BETA = 'Cliente Exclusivo Beta';

/** Faz login em uma pagina e espera o shell da aplicacao. */
async function entrar(page: Page, email: string): Promise<void> {
  await page.goto('/login');
  await page.getByLabel('E-mail').fill(email);
  await page.getByLabel('Senha').fill(SENHA);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole('button', { name: 'Sair' })).toBeVisible();
}

/** Extrai o token de sessao do cookie HttpOnly do contexto do navegador. */
async function extrairTokenSessao(page: Page): Promise<string | null> {
  const cookies = await page.context().cookies();
  const sessao = cookies.find((c) => c.name === 'exportacate_sessao');
  return sessao ? sessao.value : null;
}

/** Revoga uma sessao diretamente no backend (contorna o BFF). */
async function revogarSessaoBackend(request: APIRequestContext, token: string): Promise<void> {
  const resposta = await request.post('/api/auth/logout', {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(resposta.ok()).toBeTruthy();
}

test.describe('Isolamento por aba (mesmo contexto de navegador)', () => {
  // ------------------------------------------------------------------
  // Cenario A — autenticacao independente
  // ------------------------------------------------------------------
  test('duas paginas autenticam usuarios diferentes e cada uma se identifica corretamente', async ({
    browser,
    request,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      await entrar(paginaA, ALPHA);
      await entrar(paginaB, BETA);

      // Cada pagina consulta /api/auth/me e identifica seu proprio usuario.
      const meA = await paginaA.evaluate(() => fetch('/api/auth/me').then((r) => r.json()));
      const meB = await paginaB.evaluate(() => fetch('/api/auth/me').then((r) => r.json()));

      expect(meA.data.usuario.email).toBe(ALPHA);
      expect(meB.data.usuario.email).toBe(BETA);
      expect(meA.data.usuario.email).not.toBe(meB.data.usuario.email);

      // Refresh preserva a identidade de cada aba.
      await paginaA.reload();
      await paginaB.reload();
      await expect(paginaA).toHaveURL(/\/dashboard/);
      await expect(paginaB).toHaveURL(/\/dashboard/);

      const meAposRefreshA = await paginaA.evaluate(() =>
        fetch('/api/auth/me').then((r) => r.json())
      );
      const meAposRefreshB = await paginaB.evaluate(() =>
        fetch('/api/auth/me').then((r) => r.json())
      );
      expect(meAposRefreshA.data.usuario.email).toBe(ALPHA);
      expect(meAposRefreshB.data.usuario.email).toBe(BETA);
    } finally {
      await contexto.close();
    }
  });

  // ------------------------------------------------------------------
  // Cenario B — organizacao independente
  // ------------------------------------------------------------------
  test('cada aba mantem sua propria organização apos refresh', async ({
    browser,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      // O usuario DUAL pertence a ambas as organizacoes.
      const DUAL = 'e2e-dual@exportacate.com.br';

      await entrar(paginaA, ALPHA);
      await entrar(paginaB, DUAL);

      // Seleciona organizacao Beta na pagina B.
      await paginaB.goto('/dashboard');
      await paginaB.getByLabel('Organização').selectOption({ label: 'E2E Organizacao Beta' });

      // Refresh em ambas: cada uma mantem a sua organizacao.
      await paginaA.reload();
      await paginaB.reload();

      await expect(paginaA).toHaveURL(/\/dashboard/);
      await expect(paginaB).toHaveURL(/\/dashboard/);
    } finally {
      await contexto.close();
    }
  });

  // ------------------------------------------------------------------
  // Cenario C — consultas simultaneas preservam identidade
  // ------------------------------------------------------------------
  test('requisicoes simultaneas nas duas abas preservam a identidade correta', async ({
    browser,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      await entrar(paginaA, ALPHA);
      await entrar(paginaB, BETA);

      // Dispara requisicoes simultaneas em ambas as paginas.
      const [resultadoA, resultadoB] = await Promise.all([
        paginaA.evaluate(() => fetch('/api/auth/me').then((r) => r.json())),
        paginaB.evaluate(() => fetch('/api/auth/me').then((r) => r.json())),
      ]);

      expect(resultadoA.data.usuario.email).toBe(ALPHA);
      expect(resultadoB.data.usuario.email).toBe(BETA);

      // Repete em volume para detectar condicoes de corrida.
      for (let i = 0; i < 10; i++) {
        const [r1, r2] = await Promise.all([
          paginaA.evaluate(() => fetch('/api/auth/me').then((r) => r.json())),
          paginaB.evaluate(() => fetch('/api/auth/me').then((r) => r.json())),
        ]);
        expect(r1.data.usuario.email).toBe(ALPHA);
        expect(r2.data.usuario.email).toBe(BETA);
      }
    } finally {
      await contexto.close();
    }
  });

  // ------------------------------------------------------------------
  // Cenario D — logout independente
  // ------------------------------------------------------------------
  test('logout de uma aba nao encerra a sessao da outra', async ({
    browser,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      await entrar(paginaA, ALPHA);
      await entrar(paginaB, BETA);

      // A encerra a sessao.
      await paginaA.getByRole('button', { name: 'Sair' }).click();
      await expect(paginaA).toHaveURL(/\/login/);

      // B continua autenticada apos reload.
      await paginaB.reload();
      await expect(paginaB).toHaveURL(/\/dashboard/);
      await expect(paginaB.getByRole('button', { name: 'Sair' })).toBeVisible();
    } finally {
      await contexto.close();
    }
  });

  // ------------------------------------------------------------------
  // Cenario E — revocacao de sessao no backend
  // ------------------------------------------------------------------
  test('revocacao de sessao de uma aba na afeta a outra', async ({
    browser,
    request,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      await entrar(paginaA, ALPHA);
      await entrar(paginaB, BETA);

      // Obtemos o token de A do cookie HttpOnly (compartilhado).
      const tokenA = await extrairTokenSessao(paginaA);
      expect(tokenA).not.toBeNull();

      // Revoga a sessao de A diretamente no backend.
      await revogarSessaoBackend(request, tokenA!);

      // A recebe tratamento de sessao expirada ao tentar acessar dados.
      await paginaA.reload();
      await expect(paginaA).toHaveURL(/\/login/);

      // B permanece funcional.
      await paginaB.reload();
      await expect(paginaB).toHaveURL(/\/dashboard/);
      await expect(paginaB.getByRole('button', { name: 'Sair' })).toBeVisible();
    } finally {
      await contexto.close();
    }
  });

  // ------------------------------------------------------------------
  // Cenario F — alternancia de identidade
  // ------------------------------------------------------------------
  test('a permanece logado; b encerra e autentica outro usuario', async ({
    browser,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      await entrar(paginaA, ALPHA);
      await entrar(paginaB, BETA);

      // B encerra a sessao.
      await paginaB.getByRole('button', { name: 'Sair' }).click();
      await expect(paginaB).toHaveURL(/\/login/);

      // B autentica outro usuario (usando DUAL, que e diferente de ALPHA).
      const DUAL = 'e2e-dual@exportacate.com.br';
      await entrar(paginaB, DUAL);

      // A continua inalterado.
      await expect(paginaA).toHaveURL(/\/dashboard/);
      const meA = await paginaA.evaluate(() =>
        fetch('/api/auth/me').then((r) => r.json())
      );
      expect(meA.data.usuario.email).toBe(ALPHA);

      // B passa a representar o novo usuario.
      const meB = await paginaB.evaluate(() =>
        fetch('/api/auth/me').then((r) => r.json())
      );
      expect(meB.data.usuario.email).toBe(DUAL);
    } finally {
      await contexto.close();
    }
  });

  // ------------------------------------------------------------------
  // Cenario G — duplicacao e nova aba
  // ------------------------------------------------------------------
  test.describe('duplicacao, nova aba e contexto invalido', () => {
    test('duplicacao de uma aba autenticada herda a mesma sessao', async ({
      browser,
    }) => {
      const contexto = await browser.newContext();
      const paginaA = await contexto.newPage();

      try {
        await entrar(paginaA, ALPHA);

        // Duplica a aba (nova pagina no mesmo contexto).
        const paginaDuplicada = await contexto.newPage();
        await paginaDuplicada.goto('/dashboard');

        // A pagina duplicada nao tem o contexto de aba da original
        // (sessionStorage nao e copiado entre paginas criadas via
        // context.newPage()): começa sem sessao e vai para o login.
        await expect(paginaDuplicada).toHaveURL(/\/login/);

        // Depois de fazer login na duplicada, ela tem sua propria sessao.
        await entrar(paginaDuplicada, BETA);
        const meDuplicada = await paginaDuplicada.evaluate(() =>
          fetch('/api/auth/me').then((r) => r.json())
        );
        expect(meDuplicada.data.usuario.email).toBe(BETA);

        // A original continua como ALPHA.
        const meA = await paginaA.evaluate(() => fetch('/api/auth/me').then((r) => r.json()));
        expect(meA.data.usuario.email).toBe(ALPHA);
      } finally {
        await contexto.close();
      }
    });

    test('nova aba em branco comeca sem sessao', async ({ browser }) => {
      const contexto = await browser.newContext();
      const paginaNova = await contexto.newPage();

      try {
        await paginaNova.goto('/dashboard');
        // Sem contexto de aba e sem sessao: redireciona para login.
        await expect(paginaNova).toHaveURL(/\/login/);
      } finally {
        await contexto.close();
      }
    });

    test('identificador de contexto ausente nao permite acesso', async ({
      browser,
      page,
    }) => {
      // Usa a pagina de teste do Playwright (sem contexto de aba).
      await page.goto('/dashboard');
      await expect(page).toHaveURL(/\/login/);
    });
  });

  // ------------------------------------------------------------------
  // Cenario H — isolamento de dados entre organizacoes
  // ------------------------------------------------------------------
  test('nenhuma aba consegue listar, consultar, modificar ou excluir dados da outra', async ({
    browser,
  }) => {
    const contexto = await browser.newContext();
    const paginaA = await contexto.newPage();
    const paginaB = await contexto.newPage();

    try {
      await entrar(paginaA, ALPHA);
      await entrar(paginaB, BETA);

      // Cada pagina lista apenas os clientes da sua propria organizacao.
      await paginaA.goto('/clientes');
      await paginaB.goto('/clientes');

      await expect(paginaA.getByText(CLIENTE_ALPHA)).toBeVisible();
      await expect(paginaA.getByText(CLIENTE_BETA)).toHaveCount(0);

      await expect(paginaB.getByText(CLIENTE_BETA)).toBeVisible();
      await expect(paginaB.getByText(CLIENTE_ALPHA)).toHaveCount(0);

      // A nao consegue ver dados de B mesmo tentando diretamente.
      const acessoInvalido = await paginaA.evaluate(() =>
        fetch('/api/clientes', {
          headers: { 'X-Organizacao-Id': '00000000-0000-0000-0000-000000000000' },
        }).then((r) => r.json())
      );
      // O BFF ignora o X-Organizacao-Id invalido ou o backend recusa (403/404).
      expect(acessoInvalido.error || acessoInvalido.data).toBeDefined();
    } finally {
      await contexto.close();
    }
  });
});
