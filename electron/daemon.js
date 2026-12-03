// Talks to the xerm daemon over its unix socket: one JSON line out, one JSON line back (the same protocol lib/xerm_ui/client.py speaks).
const net = require('net');
const path = require('path');

function socketPath() {
  if (process.env.XERM_SOCKET) return process.env.XERM_SOCKET;
  const dir = process.env.XDG_RUNTIME_DIR;
  return dir ? path.join(dir, 'xerm.sock') : `/tmp/xerm-${process.getuid()}.sock`;
}

function call(op, args = null, timeoutMs = 15000, sock = socketPath()) {
  return new Promise((resolve, reject) => {
    const c = net.createConnection(sock);
    let buf = '';
    const timer = setTimeout(() => { c.destroy(); reject(new Error('xerm took too long to answer')); }, timeoutMs);
    c.on('connect', () => c.write(JSON.stringify({ op, args }) + '\n'));
    c.on('data', d => {
      buf += d;
      const i = buf.indexOf('\n');
      if (i < 0) return;
      clearTimeout(timer);
      c.end();
      try {
        const rep = JSON.parse(buf.slice(0, i));
        rep.error ? reject(new Error(rep.error)) : resolve(rep.result);
      } catch (e) { reject(e); }
    });
    c.on('error', e => { clearTimeout(timer); reject(new Error('daemon not reachable: ' + e.message)); });
  });
}

module.exports = { call, socketPath };
