async function handle(resp) {
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    try {
      const body = await resp.json()
      if (body && body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return resp.json()
}

export async function postResolve(address, signal) {
  const resp = await fetch('/api/resolve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ address }),
    signal,
  })
  return handle(resp)
}

export async function getHealth() {
  const resp = await fetch('/api/health')
  return handle(resp)
}

export async function getConfig() {
  const resp = await fetch('/api/config')
  return handle(resp)
}

export async function getEvidence(requestId) {
  const resp = await fetch(`/api/evidence/${encodeURIComponent(requestId)}`)
  return handle(resp)
}
