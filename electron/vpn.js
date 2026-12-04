// The xerm VPN (Tor or WireGuard, started from the xerm window) as a proxy for the profiles that use it. A profile set to use
// the VPN while it is not connected gets a dead address, so nothing goes out unprotected (the same rule as browser_vpn.py).
const DEAD = 'socks5://127.0.0.1:9';
function proxyFor(status, uses) {
  if (!uses) return null;
  return status && status.state === 'on' && status.port ? `socks5://127.0.0.1:${status.port}` : DEAD;
}
const describe = s => ({ on: 'Connected · ' + ((s && s.name) || ''), connecting: 'Connecting…', failed: 'Could not connect' }[(s && s.state) || 'off'] || 'Off');
module.exports = { proxyFor, describe, DEAD };
