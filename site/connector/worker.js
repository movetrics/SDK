// The connector as a Cloudflare Worker of its own (test version, or a separate address): /mcp answers, and so does
// the root, so that either URL works as a connector.
import { onRequest } from '../functions/mcp.js';

export default {
  fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname === '/mcp' || pathname === '/mcp/' || pathname === '/') return onRequest({ request, env });
    return new Response('Not found\n', { status: 404 });
  },
};
