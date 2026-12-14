package com.finace.companion;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

import org.json.JSONArray;
import org.json.JSONObject;

public class ApiClient {

    /** The server no longer accepts this phone's key: link it again. */
    public static class UnlinkedException extends IOException {
        public UnlinkedException(String message) { super(message); }
    }

    public interface ApiCallback {
        void onSuccess(JSONObject response);
        void onError(String error);
    }

    /** Swap the one-time code from the website for this phone's own key. */
    public static void link(String server, String code, String deviceName, ApiCallback callback) {
        new Thread(() -> {
            try {
                JSONObject body = new JSONObject().put("code", code).put("device_name", deviceName);
                callback.onSuccess(post(ApiConfig.link(server), null, body));
            } catch (Exception e) {
                callback.onError(e.getMessage() == null ? "Couldn't reach the Finace server." : e.getMessage());
            }
        }).start();
    }

    /** Best effort: tell the server to forget this phone's key. */
    public static void unlink(String server, String token) {
        new Thread(() -> {
            try { post(ApiConfig.unlink(server), token, new JSONObject()); } catch (Exception ignored) { }
        }).start();
    }

    public static JSONObject sync(String server, String token, JSONArray transactions) throws Exception {
        return post(ApiConfig.sync(server), token, new JSONObject().put("transactions", transactions));
    }

    /** Today's totals for the widget: safe to spend, spent this month. */
    public static JSONObject summary(String server, String token) throws Exception {
        return send("GET", ApiConfig.summary(server), token, null, null);
    }

    /** A receipt photo. The server reads the shop, the date and the total. */
    public static JSONObject receipt(String server, String token, byte[] jpeg) throws Exception {
        String edge = "finace" + java.util.UUID.randomUUID().toString().replace("-", "");
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        body.write(("--" + edge + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"receipt.jpg\"\r\n"
                + "Content-Type: image/jpeg\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        body.write(jpeg);
        body.write(("\r\n--" + edge + "--\r\n").getBytes(StandardCharsets.UTF_8));
        return send("POST", ApiConfig.receipt(server), token, "multipart/form-data; boundary=" + edge, body.toByteArray());
    }

    private static JSONObject post(String address, String token, JSONObject payload) throws Exception {
        return send("POST", address, token, "application/json; charset=utf-8", payload.toString().getBytes(StandardCharsets.UTF_8));
    }

    private static JSONObject send(String method, String address, String token, String type, byte[] body) throws Exception {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(address).openConnection();
            connection.setRequestMethod(method);
            connection.setConnectTimeout(15000);
            connection.setReadTimeout(body != null && body.length > 100_000 ? 60000 : 20000); // reading a photo takes longer
            connection.setInstanceFollowRedirects(false);
            if (token != null) connection.setRequestProperty("Authorization", "Bearer " + token);
            if (body != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", type);
                try (OutputStream output = connection.getOutputStream()) { output.write(body); }
            }
            int status = connection.getResponseCode();
            InputStream input = status >= 200 && status < 300 ? connection.getInputStream() : connection.getErrorStream();
            String response = readStream(input);
            if (status == 401 && token != null) throw new UnlinkedException(readableError(response, status));
            if (status < 200 || status >= 300) throw new IOException(readableError(response, status));
            return new JSONObject(response);
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private static String readableError(String response, int status) {
        try {
            String detail = new JSONObject(response).optString("detail", "");
            if (!detail.isEmpty()) return detail;
        } catch (Exception ignored) { }
        return "The Finace server said no (HTTP " + status + ").";
    }

    private static String readStream(InputStream input) throws IOException {
        if (input == null) return "";
        ByteArrayOutputStream result = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int length;
        try (InputStream stream = input) {
            while ((length = stream.read(buffer)) != -1) {
                result.write(buffer, 0, length);
                if (result.size() > 1_000_000) throw new IOException("The server's answer was too long.");
            }
        }
        return result.toString("UTF-8");
    }
}
