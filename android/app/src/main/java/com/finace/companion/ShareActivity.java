package com.finace.companion;

import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ImageDecoder;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.IntentCompat;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * "Share → Finace" from any app: a receipt photo, or a bank message the app
 * didn't catch. It can only add; it never shows what is in Finace.
 */
public class ShareActivity extends AppCompatActivity {

    private static final int MAX_SIDE = 1600; // sharp enough to read, small enough for mobile data
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        AuthManager auth;
        try {
            auth = new AuthManager(getApplicationContext());
        } catch (Exception e) {
            end("This phone's secure storage isn't working.");
            return;
        }
        if (!auth.isLinked()) {
            startActivity(new Intent(this, MainActivity.class));
            end("Link this phone to Finace first.");
            return;
        }
        Intent intent = getIntent();
        String type = intent.getType() == null ? "" : intent.getType();
        Uri picture = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri.class);
        if (type.startsWith("image/") && picture != null && "content".equals(picture.getScheme())) receipt(auth, picture);
        else message(intent.getStringExtra(Intent.EXTRA_TEXT));
    }

    private void message(String text) {
        TransactionParser.ParsedTransaction found = text == null || text.length() > 2000 ? null : TransactionParser.parse("", text);
        if (found == null) {
            end("There's no payment in that message.");
            return;
        }
        // Dated today and added only after a look: a shared message can be old, or not from a bank.
        boolean in = "CREDIT".equals(found.type);
        new AlertDialog.Builder(this)
                .setTitle(PaymentText.title(found.amount, found.type, found.counterparty))
                .setMessage("Add this " + (in ? "income" : "spend") + " to Finace with today's date?")
                .setPositiveButton("Add", (d, w) -> {
                    long now = System.currentTimeMillis();
                    TransactionEntity payment = new TransactionEntity(found.amount, found.type, found.accountLast4, found.reference,
                            found.counterparty, "ANDROID_SMS:SHARED", FinaceSmsReceiver.digest("shared|" + text), now);
                    WORK.execute(() -> {
                        boolean added = PaymentStore.save(getApplicationContext(), payment);
                        runOnUiThread(() -> end(added ? "Added to Finace." : "You already added this message."));
                    });
                })
                .setNegativeButton("Cancel", (d, w) -> finish())
                .setOnCancelListener(d -> finish())
                .show();
    }

    private void receipt(AuthManager auth, Uri picture) {
        AlertDialog wait = new AlertDialog.Builder(this).setTitle("Reading your receipt…")
                .setMessage("This takes a few seconds.").setCancelable(false).show();
        WORK.execute(() -> {
            String say;
            try {
                JSONObject answer = ApiClient.receipt(auth.getServer(), auth.getToken(), smallJpeg(picture));
                JSONObject told = answer.getJSONObject("message");
                say = told.optString("title") + ". " + told.optString("body");
                SyncScheduler.refreshTotals(getApplicationContext());
            } catch (ApiClient.UnlinkedException e) {
                auth.unlink(true);
                say = "This phone was removed from your Finace account. Link it again.";
            } catch (Exception e) {
                say = e.getMessage() == null ? "Couldn't read that picture." : e.getMessage();
            }
            String text = say;
            runOnUiThread(() -> {
                if (wait.isShowing() && !isFinishing()) wait.dismiss();
                end(text);
            });
        });
    }

    /** Smaller, and without the place and camera details photos carry. */
    private byte[] smallJpeg(Uri picture) throws IOException {
        Bitmap bitmap;
        if (Build.VERSION.SDK_INT >= 28) {
            bitmap = ImageDecoder.decodeBitmap(ImageDecoder.createSource(getContentResolver(), picture), (decoder, info, source) -> {
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                int side = Math.max(info.getSize().getWidth(), info.getSize().getHeight());
                if (side > MAX_SIDE) decoder.setTargetSampleSize((side + MAX_SIDE - 1) / MAX_SIDE);
            });
        } else {
            BitmapFactory.Options size = new BitmapFactory.Options();
            size.inJustDecodeBounds = true;
            try (InputStream in = getContentResolver().openInputStream(picture)) { BitmapFactory.decodeStream(in, null, size); }
            BitmapFactory.Options small = new BitmapFactory.Options();
            small.inSampleSize = Math.max(1, (Math.max(size.outWidth, size.outHeight) + MAX_SIDE - 1) / MAX_SIDE);
            try (InputStream in = getContentResolver().openInputStream(picture)) { bitmap = BitmapFactory.decodeStream(in, null, small); }
        }
        if (bitmap == null) throw new IOException("Couldn't open that picture.");
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        bitmap.compress(Bitmap.CompressFormat.JPEG, 85, out);
        bitmap.recycle();
        return out.toByteArray();
    }

    private void end(String say) {
        Toast.makeText(getApplicationContext(), say, Toast.LENGTH_LONG).show();
        finish();
    }
}
