package de.localcloud.agent;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

import org.json.JSONObject;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Background ForegroundService keeping the Android tablet connected to the Windows 11 PC server.
 * Automatically reconnects whenever the PC turns on (over LAN or Tailscale).
 */
public class AgentService extends Service {
    public static final String CHANNEL_ID = "localcloud_agent";
    public static final int NOTIF_ID = 1042;
    public static final String ACTION_START = "de.localcloud.agent.START";
    public static final String ACTION_STOP = "de.localcloud.agent.STOP";
    public static final String ACTION_STATUS = "de.localcloud.agent.STATUS";

    public static volatile String currentStatus = "Getrennt";
    public static volatile boolean isConnected = false;
    public static volatile boolean isRunning = false;

    private volatile boolean shouldRun = false;
    private Thread workerThread;
    private WsClient activeClient;
    private final ExecutorService rpcExecutor = Executors.newFixedThreadPool(4);

    @Override
    public void onCreate() {
        super.onCreate();
        createChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String act = intent != null ? intent.getAction() : ACTION_START;
        if (ACTION_STOP.equals(act)) {
            stopAgent();
            stopSelf();
            return START_NOT_STICKY;
        }
        startForegroundSafe("Verbinde mit PC...");
        startAgentLoop();
        return START_STICKY;
    }

    private void startForegroundSafe(String text) {
        Notification notif = buildNotification(text);
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } else {
            startForeground(NOTIF_ID, notif);
        }
    }

    private void startAgentLoop() {
        if (shouldRun) return;
        shouldRun = true;
        isRunning = true;

        workerThread = new Thread(() -> {
            SharedPreferences prefs = getSharedPreferences("localcloud", MODE_PRIVATE);
            while (shouldRun) {
                String serverUrl = prefs.getString("server_url", "").trim();
                String token = prefs.getString("token", "").trim();
                String deviceName = prefs.getString("device_name", Build.MODEL).trim();
                if (deviceName.isEmpty()) deviceName = "Android-Tablet";

                if (serverUrl.isEmpty() || token.isEmpty()) {
                    updateStatus("Bitte Server-Adresse & Token eingeben", false);
                    sleepQuietly(3000);
                    continue;
                }

                try {
                    String wsBase = serverUrl.replaceAll("/+$", "");
                    if (wsBase.startsWith("https://")) {
                        wsBase = "wss://" + wsBase.substring(8);
                    } else if (wsBase.startsWith("http://")) {
                        wsBase = "ws://" + wsBase.substring(7);
                    } else if (!wsBase.startsWith("ws://") && !wsBase.startsWith("wss://")) {
                        wsBase = "ws://" + wsBase;
                    }

                    String devId = "tablet-" + Math.abs(Build.MODEL.hashCode());
                    String fullUrl = wsBase + "/ws/agent?token="
                            + URLEncoder.encode(token, StandardCharsets.UTF_8.name())
                            + "&device_id=" + URLEncoder.encode(devId, StandardCharsets.UTF_8.name())
                            + "&name=" + URLEncoder.encode(deviceName, StandardCharsets.UTF_8.name())
                            + "&os=" + URLEncoder.encode("Android " + Build.VERSION.RELEASE, StandardCharsets.UTF_8.name());

                    updateStatus("Suche PC...", false);
                    final WsClient[] holder = new WsClient[1];
                    WsClient client = new WsClient(fullUrl, new WsClient.Listener() {
                        @Override
                        public void onOpen() {
                            updateStatus("Verbunden mit PC", true);
                            startKeepAlive(holder[0]);
                        }

                        @Override
                        public void onMessage(String text) {
                            handleIncoming(holder[0], text);
                        }

                        @Override
                        public void onClose(String reason) {
                            updateStatus("PC offline — warte...", false);
                        }
                    });
                    holder[0] = client;
                    activeClient = client;
                    client.connectBlocking();
                } catch (Exception e) {
                    updateStatus("PC nicht erreichbar — versuche erneut...", false);
                }

                if (shouldRun) {
                    sleepQuietly(4000);
                }
            }
            isRunning = false;
            updateStatus("Getrennt", false);
        }, "LocalCloud-Agent");
        workerThread.start();
    }

    private void startKeepAlive(WsClient client) {
        rpcExecutor.execute(() -> {
            while (shouldRun && activeClient == client && isConnected) {
                sleepQuietly(20000);
                if (!shouldRun || activeClient != client || !isConnected) break;
                try {
                    client.sendText("{\"type\":\"ping\"}");
                } catch (Exception e) {
                    break;
                }
            }
        });
    }

    private void handleIncoming(WsClient client, String text) {
        rpcExecutor.execute(() -> {
            String reqId = null;
            try {
                JSONObject req = new JSONObject(text);
                if ("pong".equals(req.optString("type"))) return;
                reqId = req.optString("req_id", "");
                if (reqId.isEmpty()) return;

                String action = req.getString("action");
                JSONObject payload = req.optJSONObject("payload");
                if (payload == null) payload = new JSONObject();

                JSONObject data = FileBridge.handle(action, payload);
                JSONObject resp = new JSONObject();
                resp.put("req_id", reqId);
                resp.put("ok", true);
                resp.put("data", data);
                client.sendText(resp.toString());
            } catch (Exception e) {
                if (reqId != null && !reqId.isEmpty()) {
                    try {
                        JSONObject err = new JSONObject();
                        err.put("req_id", reqId);
                        err.put("ok", false);
                        err.put("error", e.getMessage() != null ? e.getMessage() : "Fehler");
                        client.sendText(err.toString());
                    } catch (Exception ignored) {
                    }
                }
            }
        });
    }

    private void stopAgent() {
        shouldRun = false;
        isRunning = false;
        isConnected = false;
        if (activeClient != null) activeClient.close();
        if (workerThread != null) workerThread.interrupt();
        updateStatus("Getrennt", false);
    }

    private void updateStatus(String text, boolean connected) {
        currentStatus = text;
        isConnected = connected;
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm != null && shouldRun) {
            nm.notify(NOTIF_ID, buildNotification(text));
        }
        Intent b = new Intent(ACTION_STATUS);
        b.setPackage(getPackageName());
        b.putExtra("status", text);
        b.putExtra("connected", connected);
        sendBroadcast(b);
    }

    private Notification buildNotification(String text) {
        Intent openIntent = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(
                this, 0, openIntent,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT
        );
        return new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("LocalCloud Tablet")
                .setContentText(text)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }

    private void createChannel() {
        NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID,
                "LocalCloud Verbindung",
                NotificationManager.IMPORTANCE_LOW
        );
        ch.setDescription("Hält die lokale Verbindung zum Windows-11-PC aktiv");
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm != null) nm.createNotificationChannel(ch);
    }

    private void sleepQuietly(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
        }
    }

    @Override
    public void onDestroy() {
        stopAgent();
        rpcExecutor.shutdownNow();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
