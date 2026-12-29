package io.github.coriosdialetheia.geomaplab;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONArray;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.HashMap;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Los archivos del motor (datos y resultados) y la clave de OpenTopography, cifrada con el Keystore del teléfono. */
final class Almacen {
    private final Context c;
    final File datos, resultados, paso;
    private final Map<String, Integer> hechos = new HashMap<>();
    private final Map<String, OutputStream> abiertos = new HashMap<>();
    private String error = "";

    Almacen(Context c) {
        this.c = c.getApplicationContext();
        datos = new File(c.getFilesDir(), "datos");
        resultados = resultados(c);
        paso = new File(c.getCacheDir(), "compartir");
        datos.mkdirs();
        resultados.mkdirs();
        paso.mkdirs();
    }

    static File resultados(Context c) {
        File f = c.getExternalFilesDir("GeoMapLab");
        return f != null ? f : new File(c.getFilesDir(), "GeoMapLab");
    }

    /** Ninguna ruta puede salir de su carpeta. */
    static File dentro(File raiz, String ruta) throws IOException {
        File b = raiz.getCanonicalFile(), f = new File(b, ruta).getCanonicalFile();
        if (!f.equals(b) && !f.getPath().startsWith(b.getPath() + File.separator)) throw new SecurityException(ruta);
        return f;
    }

    File ruta(String raiz, String ruta) throws IOException { return dentro("datos".equals(raiz) ? datos : resultados, ruta); }

    // ------------------------------------------------------------ escritura por partes, en orden
    void escribir(String papel, int n, String raiz, String ruta, boolean inicio, boolean fin, String b64) {
        String k = raiz + "/" + ruta;
        try {
            File f = ruta(raiz, ruta), t = new File(f.getPath() + ".parte");
            if (inicio) {
                File d = f.getParentFile();
                if (d != null) d.mkdirs();
                OutputStream viejo = abiertos.remove(k);
                if (viejo != null) viejo.close();
                abiertos.put(k, new FileOutputStream(t));
            }
            OutputStream o = abiertos.get(k);
            if (o == null) throw new IOException(ruta);
            o.write(Base64.decode(b64, Base64.DEFAULT));
            if (fin) {
                o.close();
                abiertos.remove(k);
                if (!t.renameTo(f)) throw new IOException(ruta);
            }
        } catch (IOException | RuntimeException e) {
            error = c.getString(R.string.sin_guardar, ruta.substring(ruta.lastIndexOf('/') + 1));
        }
        listo(papel, n);
    }

    private synchronized void listo(String papel, int n) {
        hechos.put(papel, n);
        notifyAll();
    }

    /** Espera a que lo escrito hasta el número n esté en disco. Devuelve el error, si hubo. */
    synchronized String sincronizar(String papel, int n) throws InterruptedException {
        long hasta = System.currentTimeMillis() + 60000;
        while (hechos.getOrDefault(papel, 0) < n) {
            long q = hasta - System.currentTimeMillis();
            if (q <= 0) return c.getString(R.string.sin_guardar, "GeoMapLab");
            wait(q);
        }
        String e = error;
        error = "";
        return e;
    }

    // ------------------------------------------------------------ carpetas
    String lista(String raiz) throws IOException {
        JSONArray r = new JSONArray();
        File b = ruta(raiz, "");
        baja(b, b.getPath().length() + 1, r);
        return r.toString();
    }

    private void baja(File d, int corta, JSONArray r) {
        File[] hs = d.listFiles();
        if (hs == null) return;
        for (File h : hs) {
            if (h.getName().endsWith(".parte")) continue;
            r.put(new JSONArray().put(h.getPath().substring(corta)).put(h.isDirectory() ? -1 : h.length()).put(h.lastModified()));
            if (h.isDirectory()) baja(h, corta, r);
        }
    }

    void orden(String raiz, String que, String ruta, String a) throws IOException {
        File f = ruta(raiz, ruta);
        if ("carpeta".equals(que)) { f.mkdirs(); return; }
        if (f.equals(ruta(raiz, ""))) return;                          // la carpeta raíz nunca se toca
        if ("borrar".equals(que)) borrar(f);
        if ("mover".equals(que)) {
            File g = ruta(raiz, a), d = g.getParentFile();
            if (d != null) d.mkdirs();
            if (!f.renameTo(g)) throw new IOException(ruta);
        }
    }

    static void borrar(File f) {
        File[] hs = f.listFiles();
        if (hs != null) for (File h : hs) borrar(h);
        f.delete();
    }

    /** Un archivo para compartir: el mismo, o la carpeta hecha ZIP. */
    File paraCompartir(String ruta) throws IOException {
        File f = ruta("resultados", ruta);
        if (!f.isDirectory()) return f;
        File[] viejos = paso.listFiles();
        if (viejos != null) for (File v : viejos) if (System.currentTimeMillis() - v.lastModified() > 3600000) v.delete();
        File z = new File(paso, (ruta.isEmpty() ? "GeoMapLab" : ruta.replace('/', ' ')) + ".zip");
        try (ZipOutputStream o = new ZipOutputStream(new java.io.BufferedOutputStream(new FileOutputStream(z), 1 << 16))) {
            o.setLevel(1);
            mete(o, f, f.getParentFile() == null ? 0 : f.getParentFile().getPath().length() + 1);
        }
        return z;
    }

    private void mete(ZipOutputStream o, File f, int corta) throws IOException {
        File[] hs = f.listFiles();
        if (hs != null) { for (File h : hs) if (!"previews".equals(h.getName())) mete(o, h, corta); return; }
        o.putNextEntry(new ZipEntry(f.getPath().substring(corta)));
        copiar(new FileInputStream(f), o);
        o.closeEntry();
    }

    static void copiar(java.io.InputStream e, OutputStream o) throws IOException {
        try (java.io.InputStream i = e) {
            byte[] b = new byte[65536];
            for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
        }
    }

    // ------------------------------------------------------------ claves
    private SharedPreferences cofre() { return c.getSharedPreferences("claves", Context.MODE_PRIVATE); }

    private static SecretKey llave() throws Exception {
        KeyStore k = KeyStore.getInstance("AndroidKeyStore");
        k.load(null);
        if (k.containsAlias("geomaplab")) return (SecretKey) k.getKey("geomaplab", null);
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        g.init(new KeyGenParameterSpec.Builder("geomaplab", KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return g.generateKey();
    }

    void guardarClave(String papel, int n, String k, String v) {
        try {
            Cipher q = Cipher.getInstance("AES/GCM/NoPadding");
            q.init(Cipher.ENCRYPT_MODE, llave());
            byte[] iv = q.getIV(), x = q.doFinal(v.getBytes(StandardCharsets.UTF_8));
            cofre().edit().putString(k, Base64.encodeToString(ByteBuffer.allocate(12 + x.length).put(iv).put(x).array(), Base64.NO_WRAP)).commit();
        } catch (Exception e) {
            error = c.getString(R.string.sin_llavero);
        }
        listo(papel, n);
    }

    String leerClave(String k) {
        try {
            String s = cofre().getString(k, null);
            if (s == null) return "";
            byte[] b = Base64.decode(s, Base64.NO_WRAP);
            Cipher q = Cipher.getInstance("AES/GCM/NoPadding");
            q.init(Cipher.DECRYPT_MODE, llave(), new GCMParameterSpec(128, b, 0, 12));
            return new String(q.doFinal(b, 12, b.length - 12), StandardCharsets.UTF_8);
        } catch (Exception e) {
            return "";
        }
    }

    void borrarClave(String k) { cofre().edit().remove(k).commit(); }
}
