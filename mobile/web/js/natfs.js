/* Sistema de archivos del motor respaldado por el teléfono. El árbol se conoce al montar; el contenido se pide al abrir un archivo
   y lo que se escribe viaja al cerrarlo. Las carpetas de paso (.gml_*, corrida_*, temporal) solo existen en memoria. */
export function montar(M, { raiz, punto, lista, leer, escribir, orden }) {
  const FS = M.FS, B = FS.filesystems.MEMFS, PASO = /(^|\/)(\.gml_|corrida_|borrar_|temporal(\/|$))|\.(tmp|parcial)$/;
  const GRANDE = 256 * 1024;
  FS.mkdirTree(punto);
  const NAT = { mount: m => { const r = B.mount(m); envolver(r); return r; }, createNode: () => null };
  const ruta = n => { const p = []; while (n.parent !== n && n !== n.mount.root) { p.unshift(n.name); n = n.parent; } return p.join('/'); };
  const vive = r => !PASO.test(r);
  const traer = n => { if (n.pendiente == null) return; const b = leer(raiz, ruta(n)); n.contents = b; n.usedBytes = b.length; n.pendiente = null; };
  const octetos = ({ contents: c, usedBytes: u }) => c?.buffer ? new Uint8Array(c.buffer, c.byteOffset, u) : new Uint8Array(c || 0);   // a veces vienen con signo
  const soltar = n => { if (n.usedBytes > GRANDE) { n.pendiente = n.usedBytes; n.contents = new Uint8Array(0); } };
  const subir = n => { escribir(raiz, ruta(n), octetos(n)); n.sucio = false; soltar(n); };
  const subirTodo = n => { if (FS.isDir(n.mode)) { orden(raiz, 'carpeta', ruta(n)); for (const h of Object.values(n.contents)) subirTodo(h); } else if (vive(ruta(n))) subir(n); };
  function envolver(n) {
    if (n.nat) return n; n.nat = true;
    const o = n.node_ops, s = n.stream_ops, dir = FS.isDir(n.mode);
    n.node_ops = { ...o, getattr: x => { const a = o.getattr(x); if (x.pendiente != null) { a.size = x.pendiente; a.blocks = Math.ceil(a.size / a.blksize); } return a; } };
    if (dir) {
      Object.assign(n.node_ops, {
        mknod: (p, nombre, modo, dev) => { const h = envolver(o.mknod(p, nombre, modo, dev)), r = ruta(h); if (FS.isDir(modo)) { if (vive(r)) orden(raiz, 'carpeta', r); } else h.sucio = true; return h; },
        unlink: (p, nombre) => { const r = ruta(p.contents[nombre]); o.unlink(p, nombre); if (vive(r)) orden(raiz, 'borrar', r); },
        rmdir: (p, nombre) => { const r = ruta(p.contents[nombre]); o.rmdir(p, nombre); if (vive(r)) orden(raiz, 'borrar', r); },
        rename: (x, p, nombre) => {
          const de = ruta(x); o.rename(x, p, nombre); x.parent = p; x.name = nombre; const a = ruta(x);
          if (!vive(a)) return; if (vive(de)) orden(raiz, 'mover', de, a); else subirTodo(x);
        },
      });
    } else {
      n.node_ops.setattr = (x, a) => { if (a.size != null && a.size !== (x.pendiente ?? x.usedBytes)) { if (a.size) traer(x); else x.pendiente = null; x.sucio = true; } o.setattr(x, a); };
      n.stream_ops = {
        ...s,
        open: st => { st.node.abiertos = (st.node.abiertos || 0) + 1; if (st.flags & 512) st.node.pendiente = null; },
        llseek: (st, d, w) => { if (st.node.pendiente != null && w === 2) traer(st.node); return s.llseek(st, d, w); },
        read: (st, ...a) => { traer(st.node); return s.read(st, ...a); },
        write: (st, ...a) => { traer(st.node); st.node.sucio = true; return s.write(st, ...a); },
        mmap: (st, ...a) => { traer(st.node); return s.mmap(st, ...a); },
        close: st => { const x = st.node; if (--x.abiertos > 0) return; if (x.sucio) { if (vive(ruta(x))) subir(x); } else if (x.pendiente == null && vive(ruta(x))) soltar(x); },
      };
    }
    return n;
  }
  FS.mount(NAT, {}, punto);
  const base = FS.lookupPath(punto).node;
  const poner = () => {
    // se compara con lo que hay para que otro proceso vea lo que escribió el primero
    const vistos = new Set();
    for (const [r, tam, fecha] of lista(raiz)) {
      vistos.add(r); let n = base; const partes = r.split('/'), hoja = partes.pop();
      for (const p of partes) n = n.contents[p] ||= envolver(B.createNode(n, p, 16895, 0));
      let h = n.contents[hoja];
      if (tam < 0) { if (!h) envolver(B.createNode(n, hoja, 16895, 0)); continue; }
      if (h && h.fecha === fecha && (h.pendiente ?? h.usedBytes) === tam) continue;
      h ||= envolver(B.createNode(n, hoja, 33206, 0));
      h.pendiente = tam; h.contents = new Uint8Array(0); h.usedBytes = 0; h.fecha = fecha; h.sucio = false; h.mtime = h.ctime = h.atime = fecha;
    }
    const podar = (n, pre) => { for (const [k, h] of Object.entries(n.contents)) { const r = pre + k; if (!vive(r)) continue; if (FS.isDir(h.mode)) podar(h, r + '/'); if (!vistos.has(r) && !(FS.isDir(h.mode) && Object.keys(h.contents).length)) { FS.destroyNode(h); delete n.contents[k]; } } };
    podar(base, '');
  };
  poner();
  return poner;
}
