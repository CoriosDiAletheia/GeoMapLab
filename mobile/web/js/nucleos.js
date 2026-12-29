/* Bucles que en escritorio compila numba. Reciben direcciones dentro de la memoria del motor y escriben ahí mismo. */
export function nucleos(M) {
  const u8 = (p, n) => new Uint8Array(M.HEAPU8.buffer, p, n), i32 = (p, n) => new Int32Array(M.HEAPU8.buffer, p, n);
  const i16 = (p, n) => new Int16Array(M.HEAPU8.buffer, p, n), f64 = (p, n) => new Float64Array(M.HEAPU8.buffer, p, n);
  return {
    /* Por renglón, el filtro PNG (ninguno, izquierda, arriba, media o Paeth) que deja los números más chicos. */
    filtrar(pa, pp, pr, h, n, bpp) {
      const a = u8(pa, h * n), previa = u8(pp, n), r = u8(pr, h * (n + 1)), q = [0, 1, 2, 3, 4].map(() => new Uint8Array(n)), [q0, q1, q2, q3, q4] = q;
      for (let y = 0; y < h; y++) {
        const o = y * n, up = y ? a : previa, uo = y ? o - n : 0;
        let s0 = 0, s1 = 0, s2 = 0, s3 = 0, s4 = 0;
        for (let x = 0; x < n; x++) {
          const v = a[o + x], u = up[uo + x], hay = x >= bpp, i = hay ? a[o + x - bpp] : 0, d = hay ? up[uo + x - bpp] : 0;
          let A = u - d, B = i - d, C = A + B; if (A < 0) A = -A; if (B < 0) B = -B; if (C < 0) C = -C;
          const e = A <= B && A <= C ? i : B <= C ? u : d;
          const w1 = (v - i) & 255, w2 = (v - u) & 255, w3 = (v - ((i + u) >> 1)) & 255, w4 = (v - e) & 255;
          q0[x] = v; q1[x] = w1; q2[x] = w2; q3[x] = w3; q4[x] = w4;
          s0 += v < 128 ? v : 256 - v; s1 += w1 < 128 ? w1 : 256 - w1; s2 += w2 < 128 ? w2 : 256 - w2; s3 += w3 < 128 ? w3 : 256 - w3; s4 += w4 < 128 ? w4 : 256 - w4;
        }
        let m = 0, k = s0;
        if (s1 < k) { m = 1; k = s1; } if (s2 < k) { m = 2; k = s2; } if (s3 < k) { m = 3; k = s3; } if (s4 < k) m = 4;
        r[y * (n + 1)] = m; r.set(q[m], y * (n + 1) + 1);
      }
    },
    /* Inundación por prioridad (Barnes, 2014) con dirección D8. El montón desempata por orden de llegada, igual que en escritorio. */
    d8(pAlt, pDx, pDy, pMar, pRec, pOrd, h, w) {
      const n = h * w, alt = f64(pAlt, n), dx = f64(pDx, h), dy = f64(pDy, h), mar = u8(pMar, n), rec = i32(pRec, n), ord = i32(pOrd, n);
      const visto = new Uint8Array(n), sale = new Uint8Array(n), K = new Float64Array(n + 1), T = new Int32Array(n + 1), I = new Int32Array(n + 1);
      const df = [-1, -1, -1, 0, 0, 1, 1, 1], dc = [-1, 0, 1, -1, 1, -1, 0, 1], dist = new Float64Array(h * 3);
      for (let f = 0; f < h; f++) { dist[f * 3] = dx[f]; dist[f * 3 + 1] = dy[f]; dist[f * 3 + 2] = Math.hypot(dy[f], dx[f]); }
      let L = 0, turno = 0, k = 0;
      const mete = (c, i) => {
        const t = ++turno; let j = L++;
        while (j > 0) { const p = (j - 1) >> 1; if (K[p] <= c) break; K[j] = K[p]; T[j] = T[p]; I[j] = I[p]; j = p; }   // turno nuevo: en empate va después
        K[j] = c; T[j] = t; I[j] = i;
      };
      for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) { const i = f * w + c; if (!f || !c || f === h - 1 || c === w - 1 || mar[i]) { visto[i] = sale[i] = 1; mete(alt[i], i); } }
      while (L) {
        const clave = K[0], i = I[0]; L--;
        if (L) {
          const c = K[L], t = T[L], v = I[L]; let j = 0;
          for (;;) {
            let q = 2 * j + 1; if (q >= L) break;
            if (q + 1 < L && (K[q + 1] < K[q] || K[q + 1] === K[q] && T[q + 1] < T[q])) q++;
            if (c < K[q] || c === K[q] && t < T[q]) break;
            K[j] = K[q]; T[j] = T[q]; I[j] = I[q]; j = q;
          }
          K[j] = c; T[j] = t; I[j] = v;
        }
        ord[k++] = i;
        const f = (i / w) | 0, c = i - f * w;
        for (let v = 0; v < 8; v++) {
          const nf = f + df[v], nc = c + dc[v]; if (nf < 0 || nf >= h || nc < 0 || nc >= w) continue;
          const j = nf * w + nc; if (visto[j]) continue;
          visto[j] = 1;
          const zj = alt[j]; let mejor = 0, destino = i;
          for (let u = 0; u < 8; u++) {
            const a = nf + df[u], b = nc + dc[u]; if (a < 0 || a >= h || b < 0 || b >= w) continue;
            const m = a * w + b; if (!sale[m]) continue;
            const baja = (zj - alt[m]) / dist[nf * 3 + (df[u] === 0 ? 0 : dc[u] === 0 ? 1 : 2)];
            if (baja > mejor) { mejor = baja; destino = m; }
          }
          rec[j] = destino; sale[j] = 1; mete(zj > clave ? zj : clave, j);
        }
      }
    },
    /* Clase con más superficie dentro de cada píxel; en empate, la primera que llegó a ese total (como GDAL 3.12, el de escritorio). */
    modo(pA, H, W, pR, h, w, f0, pf, c0, pc) {
      const a = u8(pA, H * W), r = u8(pR, h * w), q = new Float64Array(256);
      for (let i = 0; i < h; i++) {
        const y0 = f0 + i * pf, y1 = y0 + pf, ya = Math.max(0, Math.floor(y0 + 1e-9)), yb = Math.min(H, Math.ceil(y1 - 1e-9));
        for (let j = 0; j < w; j++) {
          const x0 = c0 + j * pc, x1 = x0 + pc, xa = Math.max(0, Math.floor(x0 + 1e-9)), xb = Math.min(W, Math.ceil(x1 - 1e-9));
          let mejor = 0, mv = 0; q.fill(0);
          for (let y = ya; y < yb; y++) {
            const wy = Math.min(y1, y + 1) - Math.max(y0, y);
            for (let x = xa; x < xb; x++) { const v = a[y * W + x]; if (!v) continue; const t = q[v] += wy * (Math.min(x1, x + 1) - Math.max(x0, x)); if (t > mv + 1e-9) { mv = t; mejor = v; } }
          }
          r[i * w + j] = mejor;
        }
      }
    },
    acumular(pRec, pOrd, pAc, n) { const rec = i32(pRec, n), ord = i32(pOrd, n), ac = f64(pAc, n); for (let k = n - 1; k >= 0; k--) { const i = ord[k], r = rec[i]; if (r >= 0) ac[r] += ac[i]; } },
    aguas_arriba(pRec, pOrd, pM, n, salida) { const rec = i32(pRec, n), ord = i32(pOrd, n), m = u8(pM, n); m[salida] = 1; for (let k = 0; k < n; k++) { const r = rec[ord[k]]; if (r >= 0 && m[r]) m[ord[k]] = 1; } },
    strahler(pRec, pOrd, pCa, pS, n) {
      const rec = i32(pRec, n), ord = i32(pOrd, n), ca = u8(pCa, n), s = i16(pS, n), mayor = new Int16Array(n), veces = new Int16Array(n);
      for (let k = n - 1; k >= 0; k--) {
        const i = ord[k]; if (!ca[i]) continue;
        s[i] = mayor[i] === 0 ? 1 : veces[i] > 1 ? mayor[i] + 1 : mayor[i];
        const r = rec[i];
        if (r >= 0 && ca[r]) { if (s[i] > mayor[r]) { mayor[r] = s[i]; veces[r] = 1; } else if (s[i] === mayor[r]) veces[r]++; }
      }
    },
  };
}
