package android.print;

import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;

import java.io.File;

/** Guarda en un PDF lo que Android imprimiría, sin mostrar el diálogo. Vive en este paquete porque los constructores de las dos respuestas solo se ven desde él. */
public final class PdfGeoMapLab {
    public interface Fin { void listo(boolean bien); }

    public static void guardar(PrintDocumentAdapter a, File f, Fin fin) {
        PrintAttributes p = new PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.NA_LETTER).setResolution(new PrintAttributes.Resolution("pdf", "pdf", 300, 300)).setMinMargins(PrintAttributes.Margins.NO_MARGINS).setColorMode(PrintAttributes.COLOR_MODE_COLOR).build();
        a.onStart();
        a.onLayout(null, p, new CancellationSignal(), new PrintDocumentAdapter.LayoutResultCallback() {
            @Override public void onLayoutFinished(PrintDocumentInfo i, boolean cambio) {
                try {
                    ParcelFileDescriptor d = ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_WRITE | ParcelFileDescriptor.MODE_CREATE | ParcelFileDescriptor.MODE_TRUNCATE);
                    a.onWrite(new PageRange[]{PageRange.ALL_PAGES}, d, new CancellationSignal(), new PrintDocumentAdapter.WriteResultCallback() {
                        private void cierra(boolean bien) { try { d.close(); } catch (java.io.IOException ignorada) { /* ya está escrito */ } a.onFinish(); fin.listo(bien); }
                        @Override public void onWriteFinished(PageRange[] r) { cierra(r != null && r.length > 0); }
                        @Override public void onWriteFailed(CharSequence e) { cierra(false); }
                        @Override public void onWriteCancelled() { cierra(false); }
                    });
                } catch (java.io.IOException e) { fin.listo(false); }
            }
            @Override public void onLayoutFailed(CharSequence e) { fin.listo(false); }
            @Override public void onLayoutCancelled() { fin.listo(false); }
        }, null);
    }

    private PdfGeoMapLab() { }
}
