package io.github.coriosdialetheia.geomaplab;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/** Las descargas del motor. Varias a la vez, y «Cancelar» corta las que estén en marcha. */
final class Red {
    static final class Respuesta {
        int codigo;
        byte[] cuerpo = new byte[0];
        String tipo = "", rango = "";
    }

    static volatile boolean cancelado;
    private static final ExecutorService GRUPO = Executors.newFixedThreadPool(12);
    private static final Set<HttpURLConnection> VIVAS = Collections.newSetFromMap(new ConcurrentHashMap<>());

    static {
        System.setProperty("http.maxConnections", "12");
    }

    static void cancelar(boolean si) {
        cancelado = si;
        if (si) GRUPO.execute(() -> { for (HttpURLConnection c : VIVAS) c.disconnect(); });
    }

    static Respuesta pedir(String metodo, String url, JSONObject cabeceras, byte[] cuerpo, int segundos) {
        Respuesta r = new Respuesta();
        HttpURLConnection c = null;
        try {
            if (!url.startsWith("https://")) return r;
            c = (HttpURLConnection) new URL(url).openConnection();
            VIVAS.add(c);
            c.setConnectTimeout(10000);
            c.setReadTimeout(Math.max(5, segundos) * 1000);
            c.setRequestMethod(metodo);
            c.setRequestProperty("User-Agent", "GeoMapLab/" + BuildConfig.VERSION_NAME);
            if (cabeceras != null) for (Iterator<String> k = cabeceras.keys(); k.hasNext(); ) { String n = k.next(); c.setRequestProperty(n, cabeceras.optString(n)); }
            if (cuerpo != null) {
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(cuerpo.length);
                try (OutputStream o = c.getOutputStream()) { o.write(cuerpo); }
            }
            int codigo = c.getResponseCode();
            r.tipo = texto(c.getHeaderField("Content-Type"));
            r.rango = texto(c.getHeaderField("Content-Range"));
            InputStream e = codigo >= 400 ? c.getErrorStream() : c.getInputStream();
            if (e != null && !"HEAD".equals(metodo)) r.cuerpo = leer(e, c.getContentLength());
            r.codigo = codigo;
        } catch (IOException | RuntimeException e) {
            r.codigo = 0;                                             // sin respuesta: el motor decide si reintenta
            r.cuerpo = new byte[0];
        } finally {
            if (c != null) VIVAS.remove(c);
        }
        return r;
    }

    private static String texto(String s) { return s == null ? "" : s; }

    static byte[] leer(InputStream e, int previsto) throws IOException {
        try (InputStream i = e) {
            ByteArrayOutputStream o = new ByteArrayOutputStream(previsto > 0 ? previsto : 16384);
            byte[] b = new byte[32768];
            for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
            return o.toByteArray();
        }
    }

    /** {u: direcciones, p: [[dirección, desde, hasta]], s: segundos} → por pieza: código (4), largo (4), total del archivo (8) y los bytes. */
    static byte[] lote(JSONObject d) throws Exception {
        JSONArray u = d.getJSONArray("u"), p = d.getJSONArray("p");
        int s = d.optInt("s", 40);
        List<Future<Respuesta>> fs = new ArrayList<>();
        for (int i = 0; i < p.length(); i++) {
            JSONArray q = p.getJSONArray(i);
            String url = u.getString(q.getInt(0));
            long a = q.getLong(1), b = q.getLong(2);
            JSONObject h = a >= 0 ? new JSONObject().put("Range", "bytes=" + a + "-" + b).put("Accept-Encoding", "identity") : null;
            fs.add(GRUPO.submit(() -> cancelado ? new Respuesta() : pedir("GET", url, h, null, s)));
        }
        List<Respuesta> rs = new ArrayList<>();
        int largo = 0;
        for (Future<Respuesta> f : fs) { Respuesta r = f.get(); rs.add(r); largo += 16 + r.cuerpo.length; }
        ByteBuffer o = ByteBuffer.allocate(largo);                     // de una pieza: el WebView toma el tamaño del primer tramo que le den
        for (Respuesta r : rs) {
            long total = r.cuerpo.length;
            int k = r.rango.lastIndexOf('/');
            if (k >= 0) try { total = Long.parseLong(r.rango.substring(k + 1).trim()); } catch (NumberFormatException ignorada) { /* «*» */ }
            o.putInt(r.codigo).putInt(r.cuerpo.length).putLong(total).put(r.cuerpo);
        }
        return o.array();
    }

    private Red() { }
}
