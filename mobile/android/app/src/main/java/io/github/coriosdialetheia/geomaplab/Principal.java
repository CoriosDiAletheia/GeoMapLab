package io.github.coriosdialetheia.geomaplab;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Insets;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.print.PdfGeoMapLab;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** La única pantalla: un WebView con la app adentro, y lo que hace falta pedirle al teléfono. */
public final class Principal extends Activity {
    private static final int ARCHIVO = 1, PERMISO_LUGAR = 2, PERMISO_AVISOS = 3;
    private final Handler h = new Handler(Looper.getMainLooper());
    private final ExecutorService fondo = Executors.newSingleThreadExecutor();
    private FrameLayout marco;
    private WebView web, hoja;
    private Almacen almacen;
    private Servidor servidor;
    private ValueCallback<Uri[]> elige;
    private File foto;
    private final ArrayList<Integer> esperanLugar = new ArrayList<>();
    private Location mejor;
    private boolean siguiendo;
    private String margenes = "";

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        almacen = new Almacen(this);
        servidor = new Servidor(this, almacen);
        marco = new FrameLayout(this);
        marco.setBackgroundColor(0xff0f1210);
        setContentView(marco);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        else marco.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 29) getWindow().setNavigationBarContrastEnforced(false);
        marco.setOnApplyWindowInsetsListener((v, i) -> { orillas(i); return i; });
        WebView.setWebContentsDebuggingEnabled((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0);
        abrir();
    }

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    private void abrir() {
        web = new WebView(this);
        web.setBackgroundColor(0xff0f1210);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setTextZoom(100);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.addJavascriptInterface(new Puente(), "GMLAndroid");
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest q) { return servidor.atender(q); }

            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest q) {
                if (q.getUrl().toString().startsWith(Servidor.BASE)) return false;
                fuera(q.getUrl().toString());
                return true;
            }

            @Override public void onPageFinished(WebView v, String u) { js(margenes); }

            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {      // casi siempre falta de memoria
                marco.removeView(v);
                v.destroy();
                Servicio.poner(Principal.this, false, "");
                Toast.makeText(Principal.this, R.string.reinicio, Toast.LENGTH_LONG).show();
                abrir();
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> r, FileChooserParams p) { elegir(r, p); return true; }

            @Override public boolean onConsoleMessage(ConsoleMessage m) { android.util.Log.println(m.messageLevel() == ConsoleMessage.MessageLevel.ERROR ? android.util.Log.ERROR : android.util.Log.INFO, "GeoMapLab", m.message() + " @" + m.sourceId() + ":" + m.lineNumber()); return true; }
        });
        marco.addView(web, 0, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        web.loadUrl(Servidor.BASE + "index.html");
    }

    private void js(String codigo) { if (web != null && !codigo.isEmpty()) web.evaluateJavascript(codigo, null); }

    /** Márgenes de la barra de estado, la de navegación y el teclado, en píxeles de la página. */
    private void orillas(WindowInsets i) {
        int arriba, abajo, izq, der, teclado = 0;
        if (Build.VERSION.SDK_INT >= 30) {
            Insets b = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            arriba = b.top; abajo = b.bottom; izq = b.left; der = b.right; teclado = i.getInsets(WindowInsets.Type.ime()).bottom;
        } else { arriba = i.getSystemWindowInsetTop(); abajo = i.getSystemWindowInsetBottom(); izq = i.getSystemWindowInsetLeft(); der = i.getSystemWindowInsetRight(); if (abajo > 300) { teclado = abajo; abajo = 0; } }
        float d = getResources().getDisplayMetrics().density;
        marco.setPadding(izq, 0, der, teclado);
        margenes = "if(document.documentElement){document.documentElement.style.setProperty('--arriba','" + Math.round(arriba / d) + "px');document.documentElement.style.setProperty('--abajo','" + (teclado > 0 ? 0 : Math.round(abajo / d)) + "px');window.dispatchEvent(new Event('resize'))}";
        js(margenes);
    }

    private void contesta(int id, boolean bien, Object valor) {
        String v = valor == null ? "null" : valor instanceof String ? JSONObject.quote((String) valor) : valor.toString();
        h.post(() -> js("Nativo._r(" + id + "," + bien + "," + v + ")"));
    }

    // ------------------------------------------------------------ lo que llama la página
    private final class Puente {
        @JavascriptInterface public void escribir(String papel, int n, String raiz, String ruta, boolean inicio, boolean fin, String b64) { almacen.escribir(papel, n, raiz, ruta, inicio, fin, b64); }

        @JavascriptInterface public void clave(String papel, int n, String k, String v) { almacen.guardarClave(papel, n, k, v); }

        @JavascriptInterface public void llamar(int id, String metodo, String args) {
            if (metodo.equals("cancelar")) { Red.cancelar(args.contains("true")); contesta(id, true, null); return; }
            h.post(() -> {
                try { hacer(id, metodo, new JSONArray(args)); }
                catch (Exception e) { contesta(id, false, e.getMessage()); }
            });
        }
    }

    private void hacer(int id, String metodo, JSONArray a) throws JSONException {
        switch (metodo) {
            case "despierto":
                if (a.optBoolean(0)) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                break;
            case "servicio":
                if (a.optBoolean(0) && Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, PERMISO_AVISOS);
                if (a.optBoolean(0)) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                Servicio.poner(this, a.optBoolean(0), a.optString(1));
                break;
            case "aviso": Servicio.avisar(this, a.optString(0), a.optString(1)); break;
            case "web": fuera(a.getString(0)); break;
            case "idioma": getSharedPreferences("ajustes", MODE_PRIVATE).edit().putString("idioma", a.getString(0)).commit(); break;
            case "barra": barra(a.optBoolean(0)); break;
            case "imprimir": getSystemService(PrintManager.class).print(a.getString(0), web.createPrintDocumentAdapter(a.getString(0)), new PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).setMinMargins(PrintAttributes.Margins.NO_MARGINS).build()); break;
            case "pdf": pdf(id, a.getString(0), a.getString(1)); return;
            case "ubicacion": lugar(id); return;
            case "seguir": seguir(a.optBoolean(0)); break;
            case "abrir": case "compartir": case "descargas": archivo(id, metodo, a); return;
            default: throw new IllegalArgumentException(metodo);
        }
        contesta(id, true, null);
    }

    private void fuera(String u) {
        try { if (u.startsWith("http") || u.startsWith("mailto:") || u.startsWith("geo:")) startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(u))); }
        catch (ActivityNotFoundException e) { Toast.makeText(this, R.string.sin_app, Toast.LENGTH_LONG).show(); }
    }

    private void barra(boolean oscuros) {
        if (Build.VERSION.SDK_INT >= 30) {
            int m = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS;
            getWindow().getInsetsController().setSystemBarsAppearance(oscuros ? m : 0, m);
        }
    }

    // ------------------------------------------------------------ archivos
    private void archivo(int id, String que, JSONArray a) {
        fondo.execute(() -> {
            try {
                if (que.equals("compartir")) {
                    JSONArray rutas = a.getJSONArray(0);
                    ArrayList<Uri> us = new ArrayList<>();
                    String tipo = "application/octet-stream";
                    for (int i = 0; i < rutas.length(); i++) { File f = almacen.paraCompartir(rutas.getString(i)); us.add(Documentos.uri(this, f)); tipo = i > 0 ? "*/*" : Servidor.tipo(f.getName()); }
                    Intent t = new Intent(us.size() > 1 ? Intent.ACTION_SEND_MULTIPLE : Intent.ACTION_SEND).setType(tipo).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    if (us.size() > 1) t.putParcelableArrayListExtra(Intent.EXTRA_STREAM, us); else t.putExtra(Intent.EXTRA_STREAM, us.get(0));
                    ClipData c = ClipData.newRawUri("", us.get(0));
                    for (int i = 1; i < us.size(); i++) c.addItem(new ClipData.Item(us.get(i)));
                    t.setClipData(c);
                    h.post(() -> { startActivity(Intent.createChooser(t, null).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)); contesta(id, true, null); });
                } else if (que.equals("abrir")) {
                    File f = almacen.ruta("resultados", a.getString(0));
                    Intent t = new Intent(Intent.ACTION_VIEW).setDataAndType(Documentos.uri(this, f), Servidor.tipo(f.getName())).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    h.post(() -> {
                        try { startActivity(t); contesta(id, true, null); }
                        catch (ActivityNotFoundException e) { contesta(id, false, getString(R.string.sin_app)); }
                    });
                } else { descargar(almacen.paraCompartir(a.getString(0))); contesta(id, true, null); }
            } catch (Exception e) { contesta(id, false, e.getMessage()); }
        });
    }

    private void descargar(File f) throws IOException {
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.MediaColumns.DISPLAY_NAME, f.getName());
            v.put(MediaStore.MediaColumns.MIME_TYPE, Servidor.tipo(f.getName()));
            v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/GeoMapLab");
            Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (u == null) throw new IOException(f.getName());
            try (OutputStream o = getContentResolver().openOutputStream(u)) { Almacen.copiar(new FileInputStream(f), o); }
        } else {                                                      // Android 8 y 9: el sistema pregunta dónde
            Uri u = Documentos.uri(this, f);
            h.post(() -> startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType(Servidor.tipo(f.getName())).putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), null)));
        }
    }

    private void pdf(int id, String html, String sale) {
        hoja = new WebView(this);                                      // sin JavaScript: es un documento
        hoja.getSettings().setJavaScriptEnabled(false);
        hoja.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest q) { return servidor.atender(q); }

            @Override public void onPageFinished(WebView v, String u) {
                h.postDelayed(() -> {
                    try { PdfGeoMapLab.guardar(v.createPrintDocumentAdapter("GeoMapLab"), almacen.ruta("resultados", sale), bien -> { contesta(id, true, bien); h.post(() -> cierraHoja(v)); }); }
                    catch (Throwable e) { android.util.Log.e("GeoMapLab", "pdf", e); contesta(id, true, false); cierraHoja(v); }
                }, 400);
            }
        });
        marco.addView(hoja, 0, new FrameLayout.LayoutParams(1, 1));
        hoja.loadUrl(Servidor.BASE + "resultados/" + Uri.encode(html, "/"));
    }

    private void cierraHoja(WebView v) { marco.removeView(v); v.destroy(); if (hoja == v) hoja = null; }

    private void elegir(ValueCallback<Uri[]> r, WebChromeClient.FileChooserParams p) {
        if (elige != null) elige.onReceiveValue(null);
        elige = r;
        Intent t = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        boolean imagen = p.getAcceptTypes().length > 0 && p.getAcceptTypes()[0].startsWith("image/");
        if (imagen) t.setType("image/*");
        Intent q = Intent.createChooser(t, null);
        if (imagen) try {
            foto = new File(almacen.paso, "foto.jpg");
            new FileOutputStream(foto).close();
            Uri u = Documentos.uri(this, foto);
            Intent c = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, u).addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            c.setClipData(ClipData.newRawUri("", u));
            if (c.resolveActivity(getPackageManager()) != null) q.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{c});
        } catch (IOException e) { foto = null; }
        try { startActivityForResult(q, ARCHIVO); } catch (ActivityNotFoundException e) { elige.onReceiveValue(null); elige = null; }
    }

    @Override protected void onActivityResult(int que, int r, Intent d) {
        if (que != ARCHIVO || elige == null) return;
        Uri u = r == RESULT_OK ? d != null && d.getData() != null ? d.getData() : foto != null && foto.length() > 0 ? Uri.fromFile(foto) : null : null;
        try { if (u != null && "file".equals(u.getScheme())) u = Documentos.uri(this, foto); } catch (IOException e) { u = null; }
        elige.onReceiveValue(u == null ? null : new Uri[]{u});
        elige = null;
    }

    // ------------------------------------------------------------ ubicación
    private boolean conPermiso() { return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED; }

    private void lugar(int id) {
        esperanLugar.add(id);
        if (!conPermiso()) { requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, PERMISO_LUGAR); return; }
        escuchar();
    }

    @Override public void onRequestPermissionsResult(int que, String[] p, int[] r) {
        if (que != PERMISO_LUGAR) return;
        if (conPermiso()) escuchar(); else sinLugar(getString(R.string.sin_permiso_lugar));
    }

    private void sinLugar(String m) { for (int id : esperanLugar) contesta(id, false, m); esperanLugar.clear(); if (!siguiendo) callar(); }

    private final LocationListener oido = new LocationListener() {
        @Override public void onLocationChanged(Location l) {
            if (mejor == null || l.getAccuracy() <= mejor.getAccuracy() || l.getTime() - mejor.getTime() > 8000) mejor = l;
            if (siguiendo) js("Movil.posicion(" + texto(mejor) + ")");
            if (mejor.getAccuracy() <= 20) entregar();
        }
        @Override public void onStatusChanged(String p, int s, Bundle b) { }
        @Override public void onProviderEnabled(String p) { }
        @Override public void onProviderDisabled(String p) { }
    };

    private static String texto(Location l) {
        try { return new JSONObject().put("lat", l.getLatitude()).put("lon", l.getLongitude()).put("precision", l.hasAccuracy() ? l.getAccuracy() : 0).put("alt", l.hasAltitude() ? l.getAltitude() : JSONObject.NULL).toString(); }
        catch (JSONException e) { return "null"; }
    }

    private void entregar() {
        if (mejor == null || esperanLugar.isEmpty()) return;
        try { JSONObject o = new JSONObject(texto(mejor)); for (int id : esperanLugar) contesta(id, true, o); } catch (JSONException e) { /* no pasa */ }
        esperanLugar.clear();
        if (!siguiendo) callar();
    }

    @SuppressLint("MissingPermission")
    private void escuchar() {
        LocationManager m = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        boolean alguno = false;
        mejor = null;
        for (String p : m.getProviders(true)) if (!LocationManager.PASSIVE_PROVIDER.equals(p)) { m.requestLocationUpdates(p, 1000, 0, oido, Looper.getMainLooper()); alguno = true; }
        if (!alguno) { sinLugar(getString(R.string.sin_gps)); return; }
        h.postDelayed(this::entregar, 6000);                           // a los 6 s basta con lo mejor que haya
        h.postDelayed(() -> { if (!esperanLugar.isEmpty()) sinLugar(getString(R.string.sin_senal)); }, 25000);
    }

    private void callar() { ((LocationManager) getSystemService(Context.LOCATION_SERVICE)).removeUpdates(oido); }

    private void seguir(boolean si) { siguiendo = si; if (si && conPermiso()) escuchar(); else callar(); }

    // ------------------------------------------------------------ ciclo de vida
    @Override public void onBackPressed() { web.evaluateJavascript("typeof Movil!=='undefined'&&Movil.atras()", r -> { if (!"true".equals(r)) moveTaskToBack(true); }); }

    @Override protected void onPause() { super.onPause(); if (siguiendo) callar(); }

    @Override protected void onResume() { super.onResume(); if (siguiendo && conPermiso()) escuchar(); }

    @Override protected void onDestroy() { callar(); Servicio.poner(this, false, ""); if (web != null) { marco.removeView(web); web.destroy(); web = null; } super.onDestroy(); }
}
