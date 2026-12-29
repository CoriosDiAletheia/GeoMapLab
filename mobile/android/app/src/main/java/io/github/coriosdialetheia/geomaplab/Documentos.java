package io.github.coriosdialetheia.geomaplab;

import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.provider.DocumentsContract.Root;
import android.provider.DocumentsProvider;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;

/** Hace que «GeoMapLab» aparezca como una carpeta más en la app Archivos del teléfono, y da permiso de lectura de lo que se comparte. */
public final class Documentos extends DocumentsProvider {
    private static final String[] RAIZ = {Root.COLUMN_ROOT_ID, Root.COLUMN_FLAGS, Root.COLUMN_TITLE, Root.COLUMN_ICON, Root.COLUMN_DOCUMENT_ID, Root.COLUMN_MIME_TYPES};
    private static final String[] DOC = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_FLAGS};

    static Uri uri(android.content.Context c, File f) throws IOException {
        String r = Almacen.resultados(c).getCanonicalPath(), p = new File(c.getCacheDir(), "compartir").getCanonicalPath(), g = f.getCanonicalPath();
        String id = g.startsWith(p) ? "p:" + g.substring(p.length()) : "r:" + g.substring(r.length());
        return DocumentsContract.buildDocumentUri(BuildConfig.APPLICATION_ID + ".documentos", id);
    }

    private File archivo(String id) throws FileNotFoundException {
        try {
            File b = id.startsWith("p:") ? new File(getContext().getCacheDir(), "compartir") : Almacen.resultados(getContext());
            return Almacen.dentro(b, id.substring(2).replaceFirst("^/", ""));
        } catch (IOException | RuntimeException e) {
            throw new FileNotFoundException(id);
        }
    }

    @Override public boolean onCreate() { return true; }

    @Override public Cursor queryRoots(String[] p) {
        MatrixCursor c = new MatrixCursor(p != null ? p : RAIZ);
        c.newRow().add(Root.COLUMN_ROOT_ID, "geomaplab").add(Root.COLUMN_TITLE, "GeoMapLab").add(Root.COLUMN_ICON, R.mipmap.icono).add(Root.COLUMN_DOCUMENT_ID, "r:").add(Root.COLUMN_MIME_TYPES, "*/*").add(Root.COLUMN_FLAGS, Root.FLAG_LOCAL_ONLY);
        return c;
    }

    private void fila(MatrixCursor c, String id, File f) {
        c.newRow().add(Document.COLUMN_DOCUMENT_ID, id).add(Document.COLUMN_DISPLAY_NAME, "r:".equals(id) ? "GeoMapLab" : f.getName()).add(Document.COLUMN_MIME_TYPE, f.isDirectory() ? Document.MIME_TYPE_DIR : Servidor.tipo(f.getName()))
            .add(Document.COLUMN_SIZE, f.length()).add(Document.COLUMN_LAST_MODIFIED, f.lastModified()).add(Document.COLUMN_FLAGS, 0);
    }

    @Override public Cursor queryDocument(String id, String[] p) throws FileNotFoundException {
        MatrixCursor c = new MatrixCursor(p != null ? p : DOC);
        fila(c, id, archivo(id));
        return c;
    }

    @Override public Cursor queryChildDocuments(String id, String[] p, String orden) throws FileNotFoundException {
        MatrixCursor c = new MatrixCursor(p != null ? p : DOC);
        File[] hs = archivo(id).listFiles();
        if (hs != null) for (File h : hs) if (!h.getName().startsWith(".") && !h.getName().endsWith(".parte")) fila(c, id + "/" + h.getName(), h);
        return c;
    }

    @Override public ParcelFileDescriptor openDocument(String id, String modo, CancellationSignal s) throws FileNotFoundException {
        // solo la foto que toma la cámara se escribe desde fuera
        boolean foto = id.startsWith("p:") && id.endsWith("/foto.jpg");
        return ParcelFileDescriptor.open(archivo(id), foto ? ParcelFileDescriptor.parseMode(modo) : ParcelFileDescriptor.MODE_READ_ONLY);
    }
}
