/** @type {import('next').NextConfig} */

/**
 * Cabecalhos de seguranca aplicados a **todas** as respostas.
 *
 * A aplicacao e multi-tenant: as respostas dependem do cookie de sessao
 * (`HttpOnly`) e do cookie de organizacao — por isso `Cache-Control:
 * no-store` e `Vary: Cookie` Ensurem que nenhum cache (CDN, proxy,
 * navegador) entregue dados de um usuario/tenant a outro.
 */
const cabecalhosSeguranca = [
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'X-DNS-Prefetch-Control', value: 'off' },
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=(), interest-cohort=()' },
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
  {
    key: 'Content-Security-Policy',
    value: [
      "default-src 'self'",
      "base-uri 'self'",
      "form-action 'self'",
      "frame-ancestors 'none'",
      "object-src 'none'",
      "img-src 'self' data: blob:",
      "font-src 'self' data:",
      "style-src 'self' 'unsafe-inline'",
      // O Next.js injeta scripts inline (hidratacao): 'unsafe-inline' e
      // necessario. Em desenvolvimento o bundler tambem usa 'unsafe-eval'.
      `script-src 'self' 'unsafe-inline'${
        process.env.NODE_ENV === 'development' ? " 'unsafe-eval'" : ''
      }`,
      // O browser conversa apenas com o BFF (mesma origem).
      "connect-src 'self'",
      "upgrade-insecure-requests",
    ].join('; '),
  },
];

/** HSTS: apenas em producao (o TLS e responsabilidade da plataforma). */
if (process.env.NODE_ENV === 'production') {
  cabecalhosSeguranca.push({
    key: 'Strict-Transport-Security',
    value: 'max-age=63072000; includeSubDomains; preload',
  });
}

const nextConfig = {
  reactStrictMode: true,
  async headers() {
    return [
      {
        source: '/:path*',
        headers: cabecalhosSeguranca,
      },
      {
        // As respostas da API passam pelo BFF e dependem do cookie de
        // sessao/tenant: nunca podem ser cacheadas.
        source: '/api/:path*',
        headers: [
          { key: 'Cache-Control', value: 'no-store, no-cache, must-revalidate, private' },
          { key: 'Pragma', value: 'no-cache' },
          { key: 'Expires', value: '0' },
          { key: 'Vary', value: 'Cookie, Authorization' },
        ],
      },
    ];
  },
}

module.exports = nextConfig
