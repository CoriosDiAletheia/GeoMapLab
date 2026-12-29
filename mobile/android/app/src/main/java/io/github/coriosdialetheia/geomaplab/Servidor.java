package io.github.coriosdialetheia.geomaplab;

import android.app.ActivityManager;
import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.net.Uri;
import android.os.StatFs;
import android.util.Base64;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/** Contesta, sin salir del teléfono, lo que la página y el motor piden a la dirección interna. No abre ningún puerto. */
final class Servidor {
    static final String BASE = "https://appassets.androidplatform.net/";
    private final Context c;
    private final Almacen a;

    Servidor(Context c, Almacen a) { this.c = c.getApplicationContext(); this.a = a; }

    WebResourceResponse atender(WebResourceRequest q) {
        Uri u = q.getUrl();
        if (!"appassets.androidplatform.net".equals(u.getHost())) return null;
        String p = u.getPath() == null ? "/" : u.getPath();
        try {
            if (p.startsWith("/_n/")) return "1".equals(cabecera(q, "X-GeoMapLab")) ? nativo(p.substring(4), u) : falla(403);
            if (p.equals("/proxy")) return proxy(u.getEncodedQuery());
            if (p.startsWith("/resultados/")) {
                File f = Almacen.dentro(a.resultados, p.substring(12));
                return da(new FileInputStream(f), tipo(f.getName()), f.length());
            }
            String n = p.equals("/") ? "index.html" : p.substring(1);
            if (BuildConfig.LIGERA && n.startsWith("py/") && n.endsWith(".zip") && !n.contains("stdlib")) { File f = desempacar(n); return da(new FileInputStream(f), tipo(n), f.length()); }
            return da(c.getAssets().open(n), tipo(n), -1);
        } catch (FileNotFoundException e) {
            return falla(404);
        } catch (SecurityException e) {
            return falla(403);
        } catch (Exception e) {
            return falla(500);
        }
    }

    /** La APK ligera trae las librerías en XZ: se abren una vez, al primer arranque de cada versión, y quedan en el teléfono. */
    private synchronized File desempacar(String n) throws java.io.IOException {
        File d = new File(c.getFilesDir(), "py-" + BuildConfig.VERSION_CODE), f = new File(d, n.substring(3)), t = new File(d, n.substring(3) + ".parte");
        if (f.exists()) return f;
        d.mkdirs();
        try (java.io.OutputStream o = new java.io.FileOutputStream(t)) { Almacen.copiar(new org.tukaani.xz.XZInputStream(new java.io.BufferedInputStream(c.getAssets().open(n + ".xz"), 1 << 16)), o); }
        if (!t.renameTo(f)) throw new java.io.IOException(n);
        return f;
    }

    private static String cabecera(WebResourceRequest q, String n) {
        for (Map.Entry<String, String> e : q.getRequestHeaders().entrySet()) if (n.equalsIgnoreCase(e.getKey())) return e.getValue();
        return null;
    }

    private WebResourceResponse nativo(String que, Uri u) throws Exception {
        switch (que) {
            case "info": {
                ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo();
                ((ActivityManager) c.getSystemService(Context.ACTIVITY_SERVICE)).getMemoryInfo(m);
                return json(new JSONObject().put("plataforma", "android").put("memoria_mb", m.totalMem / 1048576).put("disco", new StatFs(a.resultados.getPath()).getTotalBytes()).put("version", BuildConfig.VERSION_NAME).put("idioma", idioma(c)).toString());
            }
            case "espera": Thread.sleep(Math.min(1000, Long.parseLong(u.getQueryParameter("ms")))); return json("null");
            case "libre": return json(String.valueOf(new StatFs(a.resultados.getPath()).getAvailableBytes()));
            case "cancelado": return json(String.valueOf(Red.cancelado));
            case "clave": {
                String k = u.getQueryParameter("k");
                if ("borrar".equals(u.getQueryParameter("que"))) { a.borrarClave(k); return json("\"\""); }
                return json(JSONObject.quote(a.leerClave(k)));
            }
            case "sincronizar": return json(new JSONObject().put("error", a.sincronizar(u.getQueryParameter("papel"), Integer.parseInt(u.getQueryParameter("n")))).toString());
            case "lista": return json(a.lista(u.getQueryParameter("raiz")));
            case "leer": { File f = a.ruta(u.getQueryParameter("raiz"), u.getQueryParameter("ruta")); return da(new FileInputStream(f), "application/octet-stream", f.length()); }
            case "orden": a.orden(u.getQueryParameter("raiz"), u.getQueryParameter("que"), u.getQueryParameter("ruta"), u.getQueryParameter("a")); return json("null");
            case "red": {
                JSONObject d = new JSONObject(u.getQueryParameter("q"));
                Red.Respuesta r = Red.pedir(d.getString("m"), d.getString("u"), d.optJSONObject("c"), d.has("b") ? Base64.decode(d.getString("b"), Base64.DEFAULT) : null, (int) d.optDouble("s", 60));
                WebResourceResponse w = da(new ByteArrayInputStream(r.cuerpo), "application/octet-stream", r.cuerpo.length);
                Map<String, String> h = new HashMap<>(w.getResponseHeaders());
                h.put("X-Estado", String.valueOf(r.codigo));
                h.put("X-Tipo", r.tipo);
                h.put("X-Rango", r.rango);
                w.setResponseHeaders(h);
                return w;
            }
            case "lote": { byte[] b = Red.lote(new JSONObject(u.getQueryParameter("q"))); return da(new ByteArrayInputStream(b), "application/octet-stream", b.length); }
            case "paquete": {
                long x = Long.parseLong(u.getQueryParameter("a")), y = Long.parseLong(u.getQueryParameter("b"));
                try (AssetFileDescriptor f = c.getAssets().openFd("infra.bin"); FileInputStream i = f.createInputStream()) {
                    byte[] b = new byte[(int) (y - x + 1)];
                    for (long s = x; s > 0; ) { long k = i.skip(s); if (k <= 0) throw new java.io.EOFException(); s -= k; }
                    int o = 0;
                    for (int n; o < b.length && (n = i.read(b, o, b.length - o)) > 0; ) o += n;
                    return da(new ByteArrayInputStream(b, 0, o), "application/octet-stream", o);
                }
            }
            default: return falla(404);
        }
    }

    /** Servicios que no dejan que una página los consulte directo. La misma lista que en escritorio. */
    private WebResourceResponse proxy(String q) throws Exception {
        String rango = null;
        if (q.startsWith("r=")) { int k = q.indexOf('&'); rango = Uri.decode(q.substring(2, k)); q = q.substring(k + 1); }
        String url = Uri.decode(q.substring(2)), sitio = Uri.parse(url).getHost();
        if (sitio == null || !java.util.Arrays.asList("copernicus-dem-30m.s3.amazonaws.com", "esa-worldcover.s3.eu-central-1.amazonaws.com", "webservices.volcano.si.edu", "gaia.inegi.org.mx").contains(sitio)) return falla(403);
        Red.Respuesta r = Red.pedir("GET", url, rango == null ? null : new JSONObject().put("Range", rango), null, 60);
        if (r.codigo != 200 && r.codigo != 206) return falla(r.codigo == 404 ? 404 : 502);
        WebResourceResponse w = da(new ByteArrayInputStream(r.cuerpo), r.tipo.split(";")[0], r.cuerpo.length);
        Map<String, String> h = new HashMap<>(w.getResponseHeaders());
        h.put("Cache-Control", "max-age=86400");
        if (!r.rango.isEmpty()) h.put("X-Content-Range", r.rango);
        w.setResponseHeaders(h);
        return w;
    }

    static String idioma(Context c) {
        String g = c.getSharedPreferences("ajustes", Context.MODE_PRIVATE).getString("idioma", "");
        return !g.isEmpty() ? g : Locale.getDefault().getLanguage().equals("es") ? "es" : "en";
    }

    private static WebResourceResponse json(String s) {
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        return da(new ByteArrayInputStream(b), "application/json", b.length);
    }

    private static WebResourceResponse da(InputStream i, String tipo, long largo) {
        Map<String, String> h = new HashMap<>();
        h.put("Cache-Control", "no-store");
        if (largo >= 0) h.put("Content-Length", String.valueOf(largo));
        return new WebResourceResponse(tipo, tipo.startsWith("text/") || tipo.endsWith("json") ? "utf-8" : null, 200, "OK", h, i);
    }

    private static WebResourceResponse falla(int codigo) {
        return new WebResourceResponse("application/json", "utf-8", codigo, "Error", new HashMap<>(), new ByteArrayInputStream("{\"error\":\"\"}".getBytes(StandardCharsets.UTF_8)));
    }

    static String tipo(String n) {
        switch (n.substring(n.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT)) {
            case "html": return "text/html";
            case "js": case "mjs": return "text/javascript";
            case "css": return "text/css";
            case "json": return "application/json";
            case "wasm": return "application/wasm";
            case "png": return "image/png";
            case "jpg": case "jpeg": return "image/jpeg";
            case "webp": return "image/webp";
            case "svg": return "image/svg+xml";
            case "ttf": return "font/ttf";
            case "pdf": return "application/pdf";
            case "csv": return "text/csv";
            case "txt": return "text/plain";
            case "tif": case "tiff": return "image/tiff";
            case "zip": return "application/zip";
            case "kml": return "application/vnd.google-earth.kml+xml";
            case "kmz": return "application/vnd.google-earth.kmz";
            case "geojson": return "application/geo+json";
            case "stl": return "model/stl";
            default: return "application/octet-stream";
        }
    }
}
