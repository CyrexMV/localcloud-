package de.localcloud.agent;

import android.Manifest;
import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

/**
 * Modern Dark-Mode UI for LocalCloud Tablet Companion App.
 */
public class MainActivity extends Activity {

    private static final int COLOR_BG = Color.parseColor("#0B0E14");
    private static final int COLOR_CARD = Color.parseColor("#151A25");
    private static final int COLOR_INPUT = Color.parseColor("#0E121A");
    private static final int COLOR_BORDER = Color.parseColor("#242C3D");
    private static final int COLOR_TEXT = Color.parseColor("#F1F5F9");
    private static final int COLOR_MUTED = Color.parseColor("#94A3B8");
    private static final int COLOR_ACCENT = Color.parseColor("#38BDF8");
    private static final int COLOR_ACCENT_FG = Color.parseColor("#08121C");
    private static final int COLOR_GREEN = Color.parseColor("#34D399");
    private static final int COLOR_WARN = Color.parseColor("#F59E0B");
    private static final int COLOR_DANGER = Color.parseColor("#EF4444");

    private TextView statusBadge;
    private TextView permStatus;
    private Button permBtn;
    private EditText urlInput;
    private EditText tokenInput;
    private EditText nameInput;
    private Button connectBtn;
    private Button disconnectBtn;

    private final BroadcastReceiver statusReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            refreshStatusUI();
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        SharedPreferences prefs = getSharedPreferences("localcloud", MODE_PRIVATE);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(COLOR_BG);
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20), dp(28), dp(20), dp(32));
        root.setGravity(Gravity.CENTER_HORIZONTAL);

        LinearLayout container = new LinearLayout(this);
        container.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        container.setLayoutParams(cp);

        // Header
        TextView title = new TextView(this);
        title.setText("LocalCloud Tablet");
        title.setTextColor(COLOR_TEXT);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 24);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        container.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("Gibt deinem Windows-11-PC über WLAN & Tailscale vollen Zugriff auf dieses Tablet.");
        subtitle.setTextColor(COLOR_MUTED);
        subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f);
        subtitle.setPadding(0, dp(4), 0, dp(20));
        container.addView(subtitle);

        // Status Card
        LinearLayout statusCard = makeCard();
        TextView stLabel = makeSectionLabel("VERBINDUNGSSTATUS");
        statusBadge = new TextView(this);
        statusBadge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        statusBadge.setTypeface(Typeface.DEFAULT_BOLD);
        statusBadge.setPadding(0, dp(6), 0, 0);
        statusCard.addView(stLabel);
        statusCard.addView(statusBadge);
        container.addView(statusCard);

        // Permission Card
        LinearLayout permCard = makeCard();
        permCard.addView(makeSectionLabel("DATEIZUGRIFF (ALLE DATEIEN)"));
        permStatus = new TextView(this);
        permStatus.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f);
        permStatus.setPadding(0, dp(6), 0, dp(10));
        permBtn = makeButton("Zugriff auf alle Dateien erlauben", COLOR_WARN, COLOR_ACCENT_FG);
        permBtn.setOnClickListener(v -> requestAllFilesPermission());
        permCard.addView(permStatus);
        permCard.addView(permBtn);
        container.addView(permCard);

        // Connection Config Card
        LinearLayout cfgCard = makeCard();
        cfgCard.addView(makeSectionLabel("PC-SERVER VERBINDUNG"));

        cfgCard.addView(makeFieldLabel("Server-Adresse (WLAN oder Tailscale)"));
        urlInput = makeInput("http://100.x.x.x:8420", InputType.TYPE_TEXT_VARIATION_URI);
        urlInput.setText(prefs.getString("server_url", ""));
        cfgCard.addView(urlInput);

        cfgCard.addView(makeFieldLabel("Verbindungs-Token (aus LocalCloud → WLAN & Tailscale)"));
        tokenInput = makeInput("Token hier einfügen", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        tokenInput.setText(prefs.getString("token", ""));
        cfgCard.addView(tokenInput);

        cfgCard.addView(makeFieldLabel("Name dieses Tablets"));
        nameInput = makeInput("Android-Tablet", InputType.TYPE_CLASS_TEXT);
        nameInput.setText(prefs.getString("device_name", Build.MODEL));
        cfgCard.addView(nameInput);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.setPadding(0, dp(16), 0, 0);

        connectBtn = makeButton("Verbinden", COLOR_ACCENT, COLOR_ACCENT_FG);
        LinearLayout.LayoutParams bp1 = new LinearLayout.LayoutParams(0, dp(46), 1f);
        bp1.setMargins(0, 0, dp(8), 0);
        connectBtn.setLayoutParams(bp1);
        connectBtn.setOnClickListener(v -> startConnection());

        disconnectBtn = makeButton("Trennen", COLOR_BORDER, COLOR_TEXT);
        LinearLayout.LayoutParams bp2 = new LinearLayout.LayoutParams(0, dp(46), 1f);
        bp2.setMargins(dp(8), 0, 0, 0);
        disconnectBtn.setLayoutParams(bp2);
        disconnectBtn.setOnClickListener(v -> stopConnection());

        btnRow.addView(connectBtn);
        btnRow.addView(disconnectBtn);
        cfgCard.addView(btnRow);

        Button openWebBtn = makeButton("PC-Dateien im Browser öffnen", COLOR_INPUT, COLOR_ACCENT);
        LinearLayout.LayoutParams bp3 = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(46)
        );
        bp3.setMargins(0, dp(10), 0, 0);
        openWebBtn.setLayoutParams(bp3);
        openWebBtn.setOnClickListener(v -> openPcInBrowser());
        cfgCard.addView(openWebBtn);

        container.addView(cfgCard);
        root.addView(container);
        scroll.addView(root);
        setContentView(scroll);

        requestNotificationPermissionIfNeeded();
    }

    @Override
    protected void onResume() {
        super.onResume();
        IntentFilter filter = new IntentFilter(AgentService.ACTION_STATUS);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(statusReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(statusReceiver, filter);
        }
        refreshPermissionUI();
        refreshStatusUI();
    }

    @Override
    protected void onPause() {
        super.onPause();
        try {
            unregisterReceiver(statusReceiver);
        } catch (Exception ignored) {
        }
    }

    private void startConnection() {
        String url = urlInput.getText().toString().trim();
        String token = tokenInput.getText().toString().trim();
        String name = nameInput.getText().toString().trim();
        if (url.isEmpty() || token.isEmpty()) {
            Toast.makeText(this, "Bitte Server-Adresse und Token eingeben", Toast.LENGTH_SHORT).show();
            return;
        }
        getSharedPreferences("localcloud", MODE_PRIVATE).edit()
                .putString("server_url", url)
                .putString("token", token)
                .putString("device_name", name.isEmpty() ? Build.MODEL : name)
                .apply();

        Intent svc = new Intent(this, AgentService.class);
        svc.setAction(AgentService.ACTION_START);
        startForegroundService(svc);
        refreshStatusUI();
    }

    private void stopConnection() {
        Intent svc = new Intent(this, AgentService.class);
        svc.setAction(AgentService.ACTION_STOP);
        startService(svc);
        refreshStatusUI();
    }

    private void openPcInBrowser() {
        String url = urlInput.getText().toString().trim();
        if (url.isEmpty()) {
            Toast.makeText(this, "Bitte zuerst die Server-Adresse eingeben", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            url = "http://" + url;
        }
        startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
    }

    private boolean hasAllFilesPermission() {
        if (Build.VERSION.SDK_INT >= 30) {
            return Environment.isExternalStorageManager();
        }
        return checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED;
    }

    private void requestAllFilesPermission() {
        if (Build.VERSION.SDK_INT >= 30) {
            try {
                Intent intent = new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION);
                intent.setData(Uri.parse("package:" + getPackageName()));
                startActivity(intent);
            } catch (Exception e) {
                startActivity(new Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION));
            }
        } else {
            requestPermissions(new String[]{
                    Manifest.permission.READ_EXTERNAL_STORAGE,
                    Manifest.permission.WRITE_EXTERNAL_STORAGE
            }, 100);
        }
    }

    private void requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 101);
            }
        }
    }

    private void refreshPermissionUI() {
        boolean granted = hasAllFilesPermission();
        if (granted) {
            permStatus.setText("Aktiv — voller Zugriff auf den Tablet-Speicher erteilt.");
            permStatus.setTextColor(COLOR_GREEN);
            permBtn.setVisibility(View.GONE);
        } else {
            permStatus.setText("Noch nicht erteilt. Tippe unten, um dem PC Zugriff auf deine Tablet-Dateien zu erlauben.");
            permStatus.setTextColor(COLOR_WARN);
            permBtn.setVisibility(View.VISIBLE);
        }
    }

    private void refreshStatusUI() {
        statusBadge.setText(AgentService.currentStatus);
        if (AgentService.isConnected) {
            statusBadge.setTextColor(COLOR_GREEN);
        } else if (AgentService.isRunning) {
            statusBadge.setTextColor(COLOR_WARN);
        } else {
            statusBadge.setTextColor(COLOR_MUTED);
        }
    }

    private LinearLayout makeCard() {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(18), dp(16), dp(18), dp(18));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(COLOR_CARD);
        bg.setCornerRadius(dp(14));
        bg.setStroke(dp(1), COLOR_BORDER);
        card.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.setMargins(0, 0, 0, dp(14));
        card.setLayoutParams(lp);
        return card;
    }

    private TextView makeSectionLabel(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(COLOR_MUTED);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setLetterSpacing(0.06f);
        return tv;
    }

    private TextView makeFieldLabel(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(COLOR_MUTED);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        tv.setPadding(0, dp(12), 0, dp(6));
        return tv;
    }

    private EditText makeInput(String hint, int inputType) {
        EditText et = new EditText(this);
        et.setHint(hint);
        et.setHintTextColor(Color.parseColor("#475569"));
        et.setTextColor(COLOR_TEXT);
        et.setInputType(inputType);
        et.setSingleLine(true);
        et.setPadding(dp(14), dp(11), dp(14), dp(11));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(COLOR_INPUT);
        bg.setCornerRadius(dp(9));
        bg.setStroke(dp(1), COLOR_BORDER);
        et.setBackground(bg);
        return et;
    }

    private Button makeButton(String text, int bgColor, int fgColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(fgColor);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(bgColor);
        bg.setCornerRadius(dp(9));
        if (bgColor == COLOR_INPUT) bg.setStroke(dp(1), COLOR_BORDER);
        b.setBackground(bg);
        return b;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
