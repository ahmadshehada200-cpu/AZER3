package com.azer.assistant;

import android.app.Activity;
import android.Manifest;
import android.content.pm.PackageManager;
import android.content.Intent;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.RecognitionListener;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import java.util.Locale;
import android.os.Bundle;
import android.graphics.Color;
import android.view.Gravity;
import android.widget.*;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

public class MainActivity extends Activity {
    private static final String KEY_ALIAS = "azer_api_token_key";
    private static final String PREF_TOKEN = "token_encrypted";

    EditText server, token, message;
    TextView chat, status;
    String cid;
    SharedPreferences prefs;
    ExecutorService worker = Executors.newSingleThreadExecutor();
    private SpeechRecognizer speechRecognizer;
    private TextToSpeech tts;
    private static final int REQ_AUDIO = 7101;

    private EditText field(String hint) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setTextColor(Color.WHITE);
        e.setHintTextColor(Color.GRAY);
        return e;
    }

    @Override
    public void onCreate(Bundle b) {
        super.onCreate(b);
        tts = new TextToSpeech(this, result -> { if (result == TextToSpeech.SUCCESS) tts.setLanguage(new Locale("ar")); });
        prefs = getSharedPreferences("azer", MODE_PRIVATE);
        cid = prefs.getString("conversation_id", UUID.randomUUID().toString());

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(18, 20, 18, 16);
        root.setBackgroundColor(Color.rgb(15, 18, 25));

        TextView title = new TextView(this);
        title.setText("AZER");
        title.setTextColor(Color.WHITE);
        title.setTextSize(28);
        title.setGravity(Gravity.CENTER);
        root.addView(title);

        server = field("رابط الخادم HTTPS");
        root.addView(server);
        token = field("رمز الوصول إلى الخادم");
        token.setInputType(129);
        root.addView(token);

        server.setText(prefs.getString("server", ""));
        try {
            String encrypted = prefs.getString(PREF_TOKEN, "");
            if (!encrypted.isEmpty()) token.setText(decryptToken(encrypted));
        } catch (Exception e) {
            prefs.edit().remove(PREF_TOKEN).apply();
        }

        Button save = new Button(this);
        save.setText("حفظ الإعدادات بأمان");
        root.addView(save);

        status = new TextView(this);
        status.setTextColor(Color.LTGRAY);
        root.addView(status);

        save.setOnClickListener(v -> {
            try {
                String encrypted = encryptToken(token.getText().toString().trim());
                prefs.edit()
                    .putString("server", server.getText().toString().trim())
                    .putString(PREF_TOKEN, encrypted)
                    .remove("token")
                    .apply();
                status.setText("تم حفظ الإعدادات بشكل مشفّر على الجهاز");
            } catch (Exception e) {
                status.setText("تعذر حفظ الرمز بأمان: " + e.getMessage());
            }
        });

        ScrollView sc = new ScrollView(this);
        chat = new TextView(this);
        chat.setTextColor(Color.WHITE);
        chat.setTextSize(16);
        sc.addView(chat);
        root.addView(sc, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1
        ));

        message = field("اكتب رسالتك إلى AZER");
        root.addView(message);

        Button send = new Button(this);
        send.setText("إرسال");
        root.addView(send);
        send.setOnClickListener(v -> send());

        Button voice = new Button(this);
        voice.setText("🎙 التحدث إلى AZER");
        root.addView(voice);
        voice.setOnClickListener(v -> startVoiceInput());

        setContentView(root);
    }


    private void startVoiceInput() {
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            status.setText("خدمة التعرف على الكلام غير متاحة على هذا الجهاز");
            return;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_AUDIO);
            return;
        }
        if (speechRecognizer != null) speechRecognizer.destroy();
        speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this);
        speechRecognizer.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle params) { runOnUiThread(() -> status.setText("AZER يستمع الآن...")); }
            @Override public void onBeginningOfSpeech() {}
            @Override public void onRmsChanged(float rmsdB) {}
            @Override public void onBufferReceived(byte[] buffer) {}
            @Override public void onEndOfSpeech() { runOnUiThread(() -> status.setText("جارٍ فهم كلامك...")); }
            @Override public void onError(int error) { runOnUiThread(() -> status.setText("لم أتمكن من فهم الصوت. اضغط للتحدث مجدداً.")); }
            @Override public void onResults(Bundle results) {
                java.util.ArrayList<String> matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (matches == null || matches.isEmpty()) return;
                String spoken = matches.get(0).trim();
                String normalized = spoken.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").toLowerCase(Locale.ROOT);
                if (normalized.contains("يا ازر") || normalized.contains("يا ايزر")) {
                    String command = spoken.replace("يا أزر", "").replace("يا ازر", "").replace("يا AZER", "").trim();
                    if (command.isEmpty()) {
                        speak("نعم، أنا هنا. ماذا تريد مني؟");
                        runOnUiThread(() -> status.setText("AZER جاهز لأمرك"));
                    } else {
                        runOnUiThread(() -> { message.setText(command); send(); });
                    }
                } else {
                    runOnUiThread(() -> status.setText("قل: يا AZER ثم اذكر طلبك."));
                }
            }
            @Override public void onPartialResults(Bundle partialResults) {}
            @Override public void onEvent(int eventType, Bundle params) {}
        });
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ar");
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "ar");
        intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3);
        speechRecognizer.startListening(intent);
    }

    private void speak(String text) {
        if (tts != null) tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "azer-voice");
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_AUDIO && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            startVoiceInput();
        } else if (requestCode == REQ_AUDIO) {
            status.setText("يحتاج AZER إلى إذن الميكروفون لتلقي أوامرك الصوتية");
        }
    }

    private SecretKey getOrCreateSecretKey() throws Exception {
        KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
        keyStore.load(null);
        if (keyStore.containsAlias(KEY_ALIAS)) {
            return (SecretKey) keyStore.getKey(KEY_ALIAS, null);
        }

        KeyGenerator generator = KeyGenerator.getInstance(
            KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore"
        );
        generator.init(new KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true)
            .build()
        );
        return generator.generateKey();
    }

    private String encryptToken(String plainText) throws Exception {
        if (plainText.isEmpty()) return "";
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateSecretKey());
        byte[] encrypted = cipher.doFinal(plainText.getBytes(StandardCharsets.UTF_8));
        String iv = Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP);
        String data = Base64.encodeToString(encrypted, Base64.NO_WRAP);
        return iv + "." + data;
    }

    private String decryptToken(String stored) throws Exception {
        String[] parts = stored.split("\\.", 2);
        if (parts.length != 2) throw new IllegalArgumentException("Invalid encrypted token");
        byte[] iv = Base64.decode(parts[0], Base64.NO_WRAP);
        byte[] data = Base64.decode(parts[1], Base64.NO_WRAP);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(
            Cipher.DECRYPT_MODE,
            getOrCreateSecretKey(),
            new GCMParameterSpec(128, iv)
        );
        return new String(cipher.doFinal(data), StandardCharsets.UTF_8);
    }

    private void send() {
        String m = message.getText().toString().trim();
        String u = server.getText().toString().trim();
        String t = token.getText().toString().trim();

        if (m.isEmpty()) return;
        if (!u.startsWith("https://") || t.isEmpty()) {
            status.setText("أدخل رابط HTTPS ورمز الوصول أولاً");
            return;
        }

        message.setText("");
        chat.append("أنت: " + m + "\n");
        status.setText("جارٍ الاتصال...");

        worker.execute(() -> {
            HttpURLConnection connection = null;
            try {
                JSONObject request = new JSONObject();
                request.put("message", m);
                request.put("conversation_id", cid);

                URL endpoint = new URL(u.replaceAll("/+$", "") + "/v1/chat");
                connection = (HttpURLConnection) endpoint.openConnection();
                connection.setRequestMethod("POST");
                connection.setConnectTimeout(20000);
                connection.setReadTimeout(60000);
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                connection.setRequestProperty("Authorization", "Bearer " + t);

                try (OutputStream out = connection.getOutputStream()) {
                    out.write(request.toString().getBytes(StandardCharsets.UTF_8));
                }

                int code = connection.getResponseCode();
                InputStream input = (code >= 200 && code < 300)
                    ? connection.getInputStream()
                    : connection.getErrorStream();

                StringBuilder body = new StringBuilder();
                if (input != null) {
                    try (BufferedReader reader = new BufferedReader(
                        new InputStreamReader(input, StandardCharsets.UTF_8)
                    )) {
                        String line;
                        while ((line = reader.readLine()) != null) body.append(line);
                    }
                }

                JSONObject result = new JSONObject(body.toString());
                if (code >= 200 && code < 300) {
                    String answer = result.optString("response", "لم يصل رد من AZER");
                    String returnedCid = result.optString("conversation_id", cid);
                    cid = returnedCid;
                    prefs.edit().putString("conversation_id", cid).apply();
                    runOnUiThread(() -> {
                        chat.append("AZER: " + answer + "\n\n");
                        status.setText("متصل");
                    });
                } else {
                    String detail = result.optString("detail", "حدث خطأ في الخادم");
                    runOnUiThread(() -> status.setText("HTTP " + code + ": " + detail));
                }
            } catch (Exception e) {
                runOnUiThread(() -> status.setText("تعذر الاتصال: " + e.getMessage()));
            } finally {
                if (connection != null) connection.disconnect();
            }
        });
    }

    @Override
    protected void onDestroy() {
        worker.shutdown();
        if (speechRecognizer != null) speechRecognizer.destroy();
        if (tts != null) tts.shutdown();
        super.onDestroy();
    }
}
