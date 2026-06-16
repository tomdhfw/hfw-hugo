// Exchanges the GitHub OAuth code for a token, then hands it to the Decap
// admin window via the postMessage handshake Decap's github backend expects.
module.exports = async (req, res) => {
  const url = new URL(req.url, `https://${req.headers.host}`);
  const code = url.searchParams.get('code');
  const state = url.searchParams.get('state');
  const cookieState = (req.headers.cookie || '')
    .split(/;\s*/)
    .map((c) => c.split('='))
    .find(([name]) => name === 'decap_oauth_state')?.[1];

  let payload;
  if (!code || !state || state !== cookieState) {
    payload = { error: 'Invalid or expired OAuth state' };
  } else {
    const tokenRes = await fetch('https://github.com/login/oauth/access_token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({
        client_id: process.env.OAUTH_CLIENT_ID,
        client_secret: process.env.OAUTH_CLIENT_SECRET,
        code,
      }),
    });
    const data = await tokenRes.json();
    payload = data.access_token
      ? { token: data.access_token, provider: 'github' }
      : { error: data.error_description || 'Token exchange failed' };
  }

  const status = payload.error ? 'error' : 'success';
  const message = `authorization:github:${status}:${JSON.stringify(payload)}`;

  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.setHeader('Set-Cookie', 'decap_oauth_state=; Path=/api; Max-Age=0');
  res.end(`<!doctype html>
<html><body><p>Authorizing…</p><script>
  (function () {
    function receiveMessage(e) {
      window.opener.postMessage(${JSON.stringify(message)}, e.origin);
      window.removeEventListener('message', receiveMessage, false);
    }
    window.addEventListener('message', receiveMessage, false);
    window.opener.postMessage('authorizing:github', '*');
  })();
</script></body></html>`);
};
