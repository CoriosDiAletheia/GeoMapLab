package io.github.coriosdialetheia.geomaplab;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

/** Mientras se hace un mapa, avisa a Android que la app está trabajando para que no la cierre al cambiar de aplicación. */
public final class Servicio extends Service {
    static void poner(Context c, boolean si, String titulo) {
        Intent i = new Intent(c, Servicio.class).putExtra("titulo", titulo);
        try {
            if (si) c.startForegroundService(i); else c.stopService(i);
        } catch (RuntimeException e) { /* en segundo plano Android puede negarlo: el cálculo sigue igual mientras la app esté abierta */ }
    }

    static Notification aviso(Context c, String canal, String titulo, String texto, boolean fijo) {
        NotificationManager m = c.getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel(canal, c.getString(fijo ? R.string.canal_trabajo : R.string.canal_listo), fijo ? NotificationManager.IMPORTANCE_LOW : NotificationManager.IMPORTANCE_DEFAULT));
        PendingIntent p = PendingIntent.getActivity(c, 0, new Intent(c, Principal.class), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(c, canal).setSmallIcon(R.drawable.marca).setColor(0xff1f4b35).setContentTitle(titulo).setContentText(texto).setStyle(new Notification.BigTextStyle().bigText(texto)).setContentIntent(p).setOngoing(fijo).setAutoCancel(!fijo).build();
    }

    static void avisar(Context c, String titulo, String texto) {
        c.getSystemService(NotificationManager.class).notify(2, aviso(c, "listo", titulo, texto, false));
    }

    @Override public int onStartCommand(Intent i, int f, int id) {
        Notification n = aviso(this, "trabajo", i == null ? "GeoMapLab" : i.getStringExtra("titulo"), getString(R.string.trabajando), true);
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC); else startForeground(1, n);
        return START_NOT_STICKY;
    }

    @Override public void onTimeout(int id, int tipo) { stopSelf(); }

    @Override public IBinder onBind(Intent i) { return null; }
}
